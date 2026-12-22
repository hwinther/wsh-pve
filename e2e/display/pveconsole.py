"""PVE's own console paths for the x86 display matrix (display_matrix.py), as the web UI uses them:

    api = Api("https://localhost:8006", "root@pam", password)       # POST /access/ticket
    vnc = vnc_websocket(api, node, vmid)                              # vncproxy + vncwebsocket
    rfb.Client(vnc["socket"], password=vnc["password"])               # RFB with VNC authentication
    cfg = api.post(f"/nodes/{node}/qemu/{vmid}/spiceproxy")           # remote-viewer settings

noVNC: `POST .../vncproxy` with websocket=1 makes qemu-server listen on a local port (for 10 s) and
set the VM's VNC password ("qm vncproxy", LC_PVE_TICKET); the browser then opens the WebSocket
`.../vncwebsocket?port=..&vncticket=..` on pveproxy with its auth cookie and speaks RFB through it,
answering the VNC authentication with the ticket (VNC uses its first 8 characters: the password
qemu-server put in front of it). WebSocket here is a small client of our own (RFC 6455, binary
frames), as the e2e image has no Python WebSocket package.

SPICE: `POST .../spiceproxy` sets a SPICE ticket (good for 30 s) and returns what remote-viewer gets:
the proxy (spiceproxy, port 3128, HTTP CONNECT), the host ("pvespiceproxy:..." which spiceproxy
checks), the TLS port, the CA and the certificate subject. spice_probe.py connects with them.
"""
import base64
import json
import os
import socket
import ssl
import struct
import time
import urllib.parse
import urllib.request


class ApiError(Exception):
    pass


def _insecure():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


class Api:
    """The PVE API through pveproxy with a ticket (cookie) and CSRF token, as the web UI uses it."""

    def __init__(self, base, user, password):
        self.base = base.rstrip("/")
        self.ctx = _insecure()
        r = self._call("POST", "/access/ticket", {"username": user, "password": password}, auth=False)
        self.ticket, self.csrf = r["ticket"], r["CSRFPreventionToken"]

    def _call(self, method, path, data=None, auth=True):
        body = urllib.parse.urlencode(data or {}).encode() if method != "GET" else None
        url = f"{self.base}/api2/json{path}"
        if method == "GET" and data:
            url += "?" + urllib.parse.urlencode(data)
        req = urllib.request.Request(url, data=body, method=method)
        if auth:
            req.add_header("Cookie", f"PVEAuthCookie={urllib.parse.quote(self.ticket)}")
            if method != "GET":
                req.add_header("CSRFPreventionToken", self.csrf)
        try:
            with urllib.request.urlopen(req, context=self.ctx, timeout=30) as resp:
                return json.load(resp)["data"]
        except urllib.error.HTTPError as ex:
            raise ApiError(f"{method} {path}: {ex.code} {ex.reason} {ex.read()[:200]!r}") from None

    def get(self, path, **data):
        return self._call("GET", path, data)

    def post(self, path, **data):
        return self._call("POST", path, data)


class WebSocket:
    """A WebSocket client (RFC 6455) over TLS with the socket interface rfb.Client needs: sendall,
    recv, settimeout, close. Binary frames, client frames masked, pings answered."""

    def __init__(self, host, port, path, headers, timeout=20):
        raw = socket.create_connection((host, port), timeout=timeout)
        self.sock = _insecure().wrap_socket(raw, server_hostname=host)
        key = base64.b64encode(os.urandom(16)).decode()
        req = [f"GET {path} HTTP/1.1", f"Host: {host}:{port}", "Upgrade: websocket", "Connection: Upgrade",
               f"Sec-WebSocket-Key: {key}", "Sec-WebSocket-Version: 13", "Sec-WebSocket-Protocol: binary",
               *[f"{k}: {v}" for k, v in headers.items()], "", ""]
        self.sock.sendall("\r\n".join(req).encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise OSError(f"WebSocket handshake: connection closed ({head[:200]!r})")
            head += chunk
        head, self.pending = head.split(b"\r\n\r\n", 1)
        status = head.split(b"\r\n", 1)[0].decode("latin-1")
        if " 101 " not in status + " ":
            raise OSError(f"WebSocket handshake: {status}")
        self.data = b""
        self.closed = False

    def settimeout(self, t):
        self.sock.settimeout(t)

    def _raw(self, n):
        while len(self.pending) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise OSError("WebSocket: connection closed")
            self.pending += chunk
        out, self.pending = self.pending[:n], self.pending[n:]
        return out

    def _send_frame(self, opcode, payload):
        n = len(payload)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(head + mask + masked)

    def sendall(self, data):
        self._send_frame(2, bytes(data))

    def recv(self, n):
        """Up to n bytes of the next binary payload ("" once the server closed)."""
        while not self.data:
            if self.closed:
                return b""
            b0, b1 = self._raw(2)
            length = b1 & 0x7F
            if length == 126:
                length = struct.unpack(">H", self._raw(2))[0]
            elif length == 127:
                length = struct.unpack(">Q", self._raw(8))[0]
            mask = self._raw(4) if b1 & 0x80 else None
            payload = self._raw(length)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            op = b0 & 0x0F
            if op in (0, 1, 2):
                self.data += payload
            elif op == 8:
                self.closed = True
            elif op == 9:
                self._send_frame(10, payload)
        out, self.data = self.data[:n], self.data[n:]
        return out

    def close(self):
        try:
            if not self.closed:
                self._send_frame(8, b"")
        except OSError:
            pass
        self.sock.close()


def vnc_websocket(api, node, vmid, host="localhost", port=8006):
    """noVNC's way in: vncproxy (websocket=1), then the vncwebsocket upgrade on pveproxy. Returns
    {"socket": WebSocket, "password": the ticket noVNC answers the VNC authentication with}."""
    r = api.post(f"/nodes/{node}/qemu/{vmid}/vncproxy", websocket=1)
    path = (f"/api2/json/nodes/{node}/qemu/{vmid}/vncwebsocket?"
            + urllib.parse.urlencode({"port": r["port"], "vncticket": r["ticket"]}))
    deadline = time.time() + 10
    while True:
        try:
            ws = WebSocket(host, port, path, {"Cookie": f"PVEAuthCookie={urllib.parse.quote(api.ticket)}"})
            break
        except OSError:
            if time.time() > deadline:
                raise
            time.sleep(0.2)
    return {"socket": ws, "password": r["ticket"], "port": r["port"]}
