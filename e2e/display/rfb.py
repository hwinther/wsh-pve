"""A small VNC (RFB 3.8) client for the x86 display matrix (display_matrix.py), the parts noVNC uses
to show a picture: security type None, a 32-bit true colour pixel format, Raw encoding and the
DesktopSize pseudo-encoding (the server tells the client the picture changed size). One connection
stays open for a whole guest run, so every size change the guest makes has to reach it.

    c = Client("/path/to/vnc.sock")       # or Client(("host", port))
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
    def __init__(self, address, timeout=10):
        family = socket.AF_UNIX if isinstance(address, str) else socket.AF_INET
        self.sock = socket.socket(family, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        self.sock.connect(address)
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
        if 1 not in types:
            raise RFBError(f"no security type None (server offers {types}): a password is set")
        self.sock.sendall(b"\x01")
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
