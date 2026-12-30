"""WebSocket text transport over the local Codex proxy pipes."""
import base64
import hashlib
import os

LIMIT = 64 << 20


class Proxy:
    def __init__(self, proc):
        self.reader, self.writer = proc.stdout, proc.stdin

    def connect(self):
        key = base64.b64encode(os.urandom(16))
        self.writer.write(b"GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\n"
                          b"Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: "
                          + key + b"\r\n\r\n")
        self.writer.flush()
        if not self.reader.readline(1024).startswith(b"HTTP/1.1 101 "):
            raise ValueError("Shared Codex app-server unavailable")
        headers = {}
        for _ in range(64):
            line = self.reader.readline(2048)
            if line == b"\r\n":
                break
            name, value = line.split(b":", 1)
            headers[name.lower()] = value.strip()
        else:
            raise ValueError("Oversized proxy headers")
        digest = hashlib.sha1(key+b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest()
        if (headers.get(b"sec-websocket-accept") != base64.b64encode(digest)
                or headers.get(b"upgrade", b"").lower() != b"websocket"
                or b"upgrade" not in headers.get(b"connection", b"").lower().split(b", ")):
            raise ValueError("Invalid proxy handshake")

    def send(self, payload, opcode=1):
        n = len(payload)
        size = bytes([128+n]) if n < 126 else (b"\xfe"+n.to_bytes(2,"big") if n < 65536
                                               else b"\xff"+n.to_bytes(8,"big"))
        mask = os.urandom(4)
        self.writer.write(bytes([128+opcode])+size+mask+
                          bytes(x ^ mask[i%4] for i,x in enumerate(payload)))
        self.writer.flush()

    def read(self, n):
        data = self.reader.read(n)
        if len(data) != n:
            raise ValueError("Codex proxy disconnected")
        return data

    def __iter__(self):
        parts = bytearray()
        expected = 1
        while True:
            a,b = self.read(2)
            op = a & 15
            if a & 112 or b & 128 or (op >= 8 and (b > 125 or a < 128)):
                raise ValueError("Invalid proxy frame")
            n = b if b < 126 else int.from_bytes(self.read(2 if b == 126 else 8),"big")
            if n + len(parts) > LIMIT:
                raise ValueError("Oversized proxy message")
            data = self.read(n)
            if op == 8:
                return
            if op == 9:
                self.send(data,10)
                continue
            if op == 10:
                continue
            if op != expected:
                raise ValueError("Unexpected proxy opcode")
            parts.extend(data)
            expected = 0
            if a & 128:
                message = parts.decode("utf8")
                parts.clear()
                expected = 1
                yield message
