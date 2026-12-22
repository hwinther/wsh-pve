"""A small VNC (RFB 3.8) client for the x86 display matrix (display_matrix.py), the parts noVNC uses
to show a picture: security type None or VNC authentication (a password: PVE's ticket), a 32-bit
true colour pixel format, Raw encoding and the DesktopSize pseudo-encoding (the server tells the
client the picture changed size). One connection stays open for a whole guest run, so every size
change the guest makes has to reach it.

    c = Client("/path/to/vnc.sock")       # or Client(("host", port))
    c = Client(sock=ws, password=ticket)   # an open transport (PVE's vncwebsocket: pveconsole.py)
    w, h, pixels = c.frame()               # a full frame (non-incremental update request)
    c.sizes                                # [(w, h), ...]: ServerInit's size, then each DesktopSize
"""
import socket
import struct
import time

RAW = 0
DESKTOP_SIZE = -223


class RFBError(Exception):
    pass


class Client:
    def __init__(self, address=None, timeout=10, password=None, sock=None):
        if sock is None:
            family = socket.AF_UNIX if isinstance(address, str) else socket.AF_INET
            sock = socket.socket(family, socket.SOCK_STREAM)
            sock.settimeout(timeout)
            sock.connect(address)
        else:
            sock.settimeout(timeout)
        self.sock = sock
        self.buf = b""
        version = self._read(12)
        if not version.startswith(b"RFB "):
            raise RFBError(f"not an RFB server: {version!r}")
        self.server_version = version.decode().strip()
        self.sock.sendall(b"RFB 003.008\n")
        n = self._read(1)[0]
        if n == 0:
            raise RFBError(f"server refused: {self._reason()}")
        types = list(self._read(n))
        self.security = None
        if password is not None and 2 in types:
            self.sock.sendall(b"\x02")
            self.sock.sendall(vnc_auth_response(password, self._read(16)))
            self.security = "vnc"
        elif 1 in types:
            self.sock.sendall(b"\x01")
            self.security = "none"
        elif 2 in types:
            raise RFBError(f"the server asks for a password (security types {types})")
        else:
            raise RFBError(f"no security type this client knows (server offers {types})")
        if struct.unpack(">I", self._read(4))[0] != 0:
            raise RFBError(f"security failed: {self._reason()}")
        self.sock.sendall(b"\x01")  # ClientInit: shared
        w, h = struct.unpack(">HH", self._read(4))
        self._read(16)  # the server's pixel format: replaced below
        self.name = self._read(struct.unpack(">I", self._read(4))[0]).decode("latin-1")
        self.width, self.height = w, h
        self.sizes = [(w, h)]
        self.pixels = bytearray(w * h * 4)
        # SetPixelFormat: 32 bpp, depth 24, little endian, true colour, 8 bits each, red at 16
        self.sock.sendall(struct.pack(">B3xBBBBHHHBBB3x", 0, 32, 24, 0, 1, 255, 255, 255, 16, 8, 0))
        encodings = [RAW, DESKTOP_SIZE]
        self.sock.sendall(struct.pack(">BxH", 2, len(encodings)) + b"".join(struct.pack(">i", e) for e in encodings))

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self.buf)))
            if not chunk:
                raise RFBError("connection closed")
            self.buf += chunk
        data, self.buf = self.buf[:n], self.buf[n:]
        return data

    def _reason(self):
        try:
            return self._read(struct.unpack(">I", self._read(4))[0]).decode("latin-1")
        except (RFBError, OSError):
            return "?"

    def _resize(self, w, h):
        self.width, self.height = w, h
        self.sizes.append((w, h))
        self.pixels = bytearray(w * h * 4)

    def frame(self, timeout=20):
        """Ask for the whole picture and read updates until it has come: (w, h, RGB bytes)."""
        self.sock.sendall(struct.pack(">BBHHHH", 3, 0, 0, 0, self.width, self.height))
        covered, deadline = 0, time.time() + timeout
        while covered < self.width * self.height:
            if time.time() > deadline:
                raise RFBError(f"no full frame within {timeout} s ({covered} of {self.width * self.height} pixels)")
            kind = self._read(1)[0]
            if kind == 0:  # FramebufferUpdate
                self._read(1)
                for _ in range(struct.unpack(">H", self._read(2))[0]):
                    x, y, w, h, enc = struct.unpack(">HHHHi", self._read(12))
                    if enc == DESKTOP_SIZE:
                        self._resize(w, h)
                        covered = 0
                        # the size changed: ask again for the new whole picture
                        self.sock.sendall(struct.pack(">BBHHHH", 3, 0, 0, 0, w, h))
                    elif enc == RAW:
                        data = self._read(w * h * 4)
                        for row in range(h):
                            start = ((y + row) * self.width + x) * 4
                            self.pixels[start:start + w * 4] = data[row * w * 4:(row + 1) * w * 4]
                        covered += w * h
                    else:
                        raise RFBError(f"encoding {enc} the client didn't ask for")
            elif kind == 1:  # SetColourMapEntries: not with true colour, but read it
                self._read(1)
                _, n = struct.unpack(">HH", self._read(4))
                self._read(6 * n)
            elif kind == 2:  # Bell
                pass
            elif kind == 3:  # ServerCutText
                self._read(3)
                self._read(struct.unpack(">I", self._read(4))[0])
            else:
                raise RFBError(f"server message type {kind}")
        rgb = bytearray(self.width * self.height * 3)
        rgb[0::3] = self.pixels[2::4]
        rgb[1::3] = self.pixels[1::4]
        rgb[2::3] = self.pixels[0::4]
        return self.width, self.height, bytes(rgb)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


# --- DES, for RFB's VNC authentication (not in Python's library); as e2e/3dfx/win98/win98_test.py ---

_DES_IP = [58, 50, 42, 34, 26, 18, 10, 2, 60, 52, 44, 36, 28, 20, 12, 4, 62, 54, 46, 38, 30, 22, 14, 6,
           64, 56, 48, 40, 32, 24, 16, 8, 57, 49, 41, 33, 25, 17, 9, 1, 59, 51, 43, 35, 27, 19, 11, 3,
           61, 53, 45, 37, 29, 21, 13, 5, 63, 55, 47, 39, 31, 23, 15, 7]
_DES_FP = [40, 8, 48, 16, 56, 24, 64, 32, 39, 7, 47, 15, 55, 23, 63, 31, 38, 6, 46, 14, 54, 22, 62, 30,
           37, 5, 45, 13, 53, 21, 61, 29, 36, 4, 44, 12, 52, 20, 60, 28, 35, 3, 43, 11, 51, 19, 59, 27,
           34, 2, 42, 10, 50, 18, 58, 26, 33, 1, 41, 9, 49, 17, 57, 25]
_DES_E = [32, 1, 2, 3, 4, 5, 4, 5, 6, 7, 8, 9, 8, 9, 10, 11, 12, 13, 12, 13, 14, 15, 16, 17,
          16, 17, 18, 19, 20, 21, 20, 21, 22, 23, 24, 25, 24, 25, 26, 27, 28, 29, 28, 29, 30, 31, 32, 1]
_DES_P = [16, 7, 20, 21, 29, 12, 28, 17, 1, 15, 23, 26, 5, 18, 31, 10, 2, 8, 24, 14, 32, 27, 3, 9,
          19, 13, 30, 6, 22, 11, 4, 25]
_DES_PC1 = [57, 49, 41, 33, 25, 17, 9, 1, 58, 50, 42, 34, 26, 18, 10, 2, 59, 51, 43, 35, 27, 19, 11, 3,
            60, 52, 44, 36, 63, 55, 47, 39, 31, 23, 15, 7, 62, 54, 46, 38, 30, 22, 14, 6, 61, 53, 45, 37,
            29, 21, 13, 5, 28, 20, 12, 4]
_DES_PC2 = [14, 17, 11, 24, 1, 5, 3, 28, 15, 6, 21, 10, 23, 19, 12, 4, 26, 8, 16, 7, 27, 20, 13, 2,
            41, 52, 31, 37, 47, 55, 30, 40, 51, 45, 33, 48, 44, 49, 39, 56, 34, 53, 46, 42, 50, 36, 29, 32]
_DES_SHIFTS = [1, 1, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 1]
_DES_S = [[int(x) for x in s.split()] for s in (
    "14 4 13 1 2 15 11 8 3 10 6 12 5 9 0 7 0 15 7 4 14 2 13 1 10 6 12 11 9 5 3 8 "
    "4 1 14 8 13 6 2 11 15 12 9 7 3 10 5 0 15 12 8 2 4 9 1 7 5 11 3 14 10 0 6 13",
    "15 1 8 14 6 11 3 4 9 7 2 13 12 0 5 10 3 13 4 7 15 2 8 14 12 0 1 10 6 9 11 5 "
    "0 14 7 11 10 4 13 1 5 8 12 6 9 3 2 15 13 8 10 1 3 15 4 2 11 6 7 12 0 5 14 9",
    "10 0 9 14 6 3 15 5 1 13 12 7 11 4 2 8 13 7 0 9 3 4 6 10 2 8 5 14 12 11 15 1 "
    "13 6 4 9 8 15 3 0 11 1 2 12 5 10 14 7 1 10 13 0 6 9 8 7 4 15 14 3 11 5 2 12",
    "7 13 14 3 0 6 9 10 1 2 8 5 11 12 4 15 13 8 11 5 6 15 0 3 4 7 2 12 1 10 14 9 "
    "10 6 9 0 12 11 7 13 15 1 3 14 5 2 8 4 3 15 0 6 10 1 13 8 9 4 5 11 12 7 2 14",
    "2 12 4 1 7 10 11 6 8 5 3 15 13 0 14 9 14 11 2 12 4 7 13 1 5 0 15 10 3 9 8 6 "
    "4 2 1 11 10 13 7 8 15 9 12 5 6 3 0 14 11 8 12 7 1 14 2 13 6 15 0 9 10 4 5 3",
    "12 1 10 15 9 2 6 8 0 13 3 4 14 7 5 11 10 15 4 2 7 12 9 5 6 1 13 14 0 11 3 8 "
    "9 14 15 5 2 8 12 3 7 0 4 10 1 13 11 6 4 3 2 12 9 5 15 10 11 14 1 7 6 0 8 13",
    "4 11 2 14 15 0 8 13 3 12 9 7 5 10 6 1 13 0 11 7 4 9 1 10 14 3 5 12 2 15 8 6 "
    "1 4 11 13 12 3 7 14 10 15 6 8 0 5 9 2 6 11 13 8 1 4 10 7 9 5 0 15 14 2 3 12",
    "13 2 8 4 6 15 11 1 10 9 3 14 5 0 12 7 1 15 13 8 10 3 7 4 12 5 6 11 0 14 9 2 "
    "7 11 4 1 9 12 14 2 0 6 10 13 15 3 5 8 2 1 14 7 4 10 8 13 15 12 9 0 3 5 6 11")]


def _des_perm(v, table, width):
    out = 0
    for p in table:
        out = (out << 1) | ((v >> (width - p)) & 1)
    return out


def des_encrypt(key, block):
    """One 8-byte block of DES (ECB)."""
    k = _des_perm(int.from_bytes(key, "big"), _DES_PC1, 64)
    c, d = k >> 28, k & 0xFFFFFFF
    subkeys = []
    for s in _DES_SHIFTS:
        c = ((c << s) | (c >> (28 - s))) & 0xFFFFFFF
        d = ((d << s) | (d >> (28 - s))) & 0xFFFFFFF
        subkeys.append(_des_perm((c << 28) | d, _DES_PC2, 56))
    v = _des_perm(int.from_bytes(block, "big"), _DES_IP, 64)
    left, right = v >> 32, v & 0xFFFFFFFF
    for sk in subkeys:
        x = _des_perm(right, _DES_E, 32) ^ sk
        f = 0
        for i in range(8):
            six = (x >> (42 - 6 * i)) & 0x3F
            f = (f << 4) | _DES_S[i][(((six & 0x20) >> 4) | (six & 1)) * 16 + ((six >> 1) & 0xF)]
        left, right = right, left ^ _des_perm(f, _DES_P, 32)
    return _des_perm((right << 32) | left, _DES_FP, 64).to_bytes(8, "big")


def vnc_auth_response(password, challenge):
    """The VNC authentication's reply: the 16-byte challenge encrypted with the password (its first
    8 bytes, zero padded) as the DES key, each key byte's bits mirrored."""
    key = bytes(int(f"{b:08b}"[::-1], 2) for b in password.encode()[:8].ljust(8, b"\0"))
    return des_encrypt(key, challenge[:8]) + des_encrypt(key, challenge[8:16])
