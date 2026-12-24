"""A small WebSocket client, for Gemini's live voice. Encrypted connections only."""

import base64, hashlib, os, socket, ssl, struct, threading

from .win import Problem

MAX_MESSAGE = 32 * 1024 * 1024


class Closed(Problem):
    def __init__(self, code, why):
        super().__init__(why or f"The connection closed (code {code}).")
        self.code = code


class WebSocket:
    def __init__(self, host, path, headers, timeout=10):
        self._lock, self._in = threading.Lock(), b""
        try:
            raw = socket.create_connection((host, 443), timeout)
            raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self._s = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
            nonce = base64.b64encode(os.urandom(16)).decode()
            lines = [f"GET {path} HTTP/1.1", f"Host: {host}", "Upgrade: websocket", "Connection: Upgrade",
                     f"Sec-WebSocket-Key: {nonce}", "Sec-WebSocket-Version: 13", *(f"{k}: {v}" for k, v in headers.items())]
            self._s.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
            while b"\r\n\r\n" not in self._in:
                if len(self._in) > 65536:
                    raise Problem("The server gave a strange answer.")
                self._more()
            head, self._in = self._in.split(b"\r\n\r\n", 1)
        except OSError as e:
            raise Problem(f"Could not reach Gemini: {e}")
        status, *rest = head.decode("latin-1").split("\r\n")
        fields = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in rest)}
        proof = base64.b64encode(hashlib.sha1((nonce + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        if status.split(" ")[1:2] != ["101"] or fields.get("sec-websocket-accept") != proof:
            self.close()
            raise Closed(int((status.split(" ") + ["0", "0"])[1] or 0), f"Gemini refused the live connection ({status[9:80]}).")
        self._s.settimeout(None)

    def _more(self):
        got = self._s.recv(65536)
        if not got:
            raise Closed(1006, "The connection to Gemini was lost.")
        self._in += got

    def _take(self, n):
        while len(self._in) < n:
            self._more()
        out, self._in = self._in[:n], self._in[n:]
        return out

    def _frame(self, kind, data):
        n, mask = len(data), os.urandom(4)
        size = struct.pack("!B", 128 | n) if n < 126 else struct.pack("!BH", 254, n) if n < 65536 else struct.pack("!BQ", 255, n)
        pad = (mask * (n // 4 + 1))[:n]
        body = (int.from_bytes(data, "little") ^ int.from_bytes(pad, "little")).to_bytes(n, "little")
        with self._lock:
            self._s.sendall(bytes([128 | kind]) + size + mask + body)

    def send(self, text):
        try:
            self._frame(1, text.encode())
        except OSError:
            raise Closed(1006, "The connection to Gemini was lost.")

    def receive(self):
        """The next whole message, as bytes."""
        whole = b""
        try:
            while True:
                a, b = self._take(2)
                n = b & 127
                if n > 125:
                    n = int.from_bytes(self._take(2 if n == 126 else 8), "big")
                if len(whole) + n > MAX_MESSAGE:
                    raise Closed(1009, "Gemini sent too much at once.")
                data, kind = self._take(n), a & 15
                if kind == 8:
                    raise Closed(int.from_bytes(data[:2], "big"), data[2:].decode("utf-8", "replace"))
                if kind == 9:
                    self._frame(10, data)
                elif kind in (0, 1, 2):
                    whole += data
                    if a & 128:
                        return whole
        except OSError:
            raise Closed(1006, "The connection to Gemini was lost.")

    def close(self):
        try:
            self._s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._s.close()
