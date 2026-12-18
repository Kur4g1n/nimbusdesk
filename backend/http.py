import json
from http.server import BaseHTTPRequestHandler

from backend.storage import TOKENS, db


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, data, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode())

    def do_GET(self):
        with db() as d:
            self.reply({"chunks": d.execute("select count(*) from docs").fetchone()[0]})

    def do_POST(self):
        scheme, _, token = self.headers.get("Authorization", "").partition(" ")
        u = TOKENS.get(token) if scheme.lower() == "bearer" else None
        if not u:
            return self.reply({}, 401)
        try:
            n = int(self.headers["Content-Length"])
            if not 0 < n <= 16384:
                raise ValueError()
            body = json.loads(self.rfile.read(n))
            if not isinstance(body, dict):
                raise ValueError()
            with db() as d:
                self.process(d, u, body)
        except PermissionError:
            self.reply({}, 403)
        except (KeyError, ValueError, TypeError, StopIteration):
            self.reply({}, 400)
