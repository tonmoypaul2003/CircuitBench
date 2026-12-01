"""Single-device LAN transport. Desktop owns and validates all canvas edits."""
import hmac
import json
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Full, Queue
from secrets import randbits, token_urlsafe
from threading import Lock, Thread

MAX_REQUEST = 384 * 1024
MAX_UPLOAD = 24 * 1024 * 1024
DESKTOP_SHARE_PORT = 8766


class StudioServer(ThreadingHTTPServer):
    def server_bind(self):
        if sys.platform == "win32":
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class CanvasShare:
    def __init__(self, port=0, token=None):
        page = Path(__file__).with_name("web_canvas.html").read_bytes()
        self.token = token if token is not None else token_urlsafe(16)
        self.client = None
        self.operations = Queue(maxsize=32)
        self.uploads = Queue(maxsize=1)
        self.lock = Lock()
        # A browser left open across a restart must receive fresh state even
        # when its last revision count matches the new server's count.
        self.revision = randbits(48)
        self.state = {}
        self.photo = None
        share = self

        class Handler(BaseHTTPRequestHandler):
            def setup(self):
                super().setup()
                self.connection.settimeout(4)

            def log_message(self, *_):
                pass

            def send_data(self, status, data, kind="application/json; charset=utf-8"):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Content-Security-Policy",
                                 "default-src 'none'; script-src 'unsafe-inline'; "
                                 "style-src 'unsafe-inline'; img-src data:; connect-src 'self'")
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError, TimeoutError):
                    pass

            def send_json(self, status, data):
                self.send_data(status, json.dumps(data, ensure_ascii=False).encode("utf-8"))

            def authorize(self, claim=False):
                token = self.headers.get("Authorization", "")
                client = self.headers.get("X-Studio-Client", "")
                if not hmac.compare_digest(token.encode(), f"Bearer {share.token}".encode()) or not (
                    16 <= len(client) <= 90 and all(c.isascii() and (c.isalnum() or c in "-_") for c in client)
                ):
                    self.send_json(403, {"error": "Open the pairing link shown in CircuitBench."})
                    return False
                with share.lock:
                    if claim and share.client is None:
                        share.client = client
                    allowed = share.client == client
                if not allowed:
                    self.send_json(409, {"error": "Another device is paired. Stop sharing in CircuitBench to reset it."})
                return allowed

            def do_GET(self):
                if self.path == "/":
                    self.send_data(200, page, "text/html; charset=utf-8")
                elif self.path == "/photo":
                    if self.authorize():
                        with share.lock:
                            photo = share.photo
                        self.send_json(200, {"photo": photo})
                elif self.path.startswith("/state?"):
                    if self.authorize(claim=True):
                        revision = self.path.partition("?")[2]
                        with share.lock:
                            state = ({"revision": share.revision} if revision == str(share.revision)
                                     else {"revision": share.revision, **share.state})
                        self.send_json(200, state)
                else:
                    self.send_json(404, {"error": "Not found."})

            def do_POST(self):
                if self.path not in ("/edit","/open"):
                    self.send_json(404, {"error": "Not found."})
                    return
                if not self.authorize():
                    return
                try:
                    size = int(self.headers.get("Content-Length", 0))
                    if not 0 < size <= (MAX_UPLOAD if self.path=="/open" else MAX_REQUEST):
                        raise ValueError
                    operation = json.loads(self.rfile.read(size))
                    if not isinstance(operation, dict):
                        raise ValueError
                    if self.path=="/open":
                        operation["action"]="open"
                        share.uploads.put_nowait(operation)
                    else:
                        if operation.get("action")=="open":
                            raise ValueError
                        share.operations.put_nowait(operation)
                except (ValueError, TimeoutError):
                    self.send_json(400, {"error": "Invalid canvas edit."})
                    return
                except Full:
                    self.send_json(429, {"error": "CircuitBench is busy. Try again."})
                    return
                self.send_json(202, {"queued": True})

        self.server = StudioServer(("0.0.0.0", port), Handler)
        self.server_thread = Thread(target=self.server.serve_forever, args=(.05,), daemon=True)
        self.server_thread.start()

    @property
    def port(self):
        return self.server.server_port

    def publish(self, state, photo=None):
        with self.lock:
            self.revision += 1
            self.state = state
            self.photo = photo

    def close(self):
        self.server.shutdown()
        self.server.server_close()
