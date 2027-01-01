"""Read-only, offline DaDa DoT public dashboard. Standard library only."""
import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent / "web"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/fixture.json": ("fixture.json", "application/json; charset=utf-8"),
}
POLICY = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"

class Handler(BaseHTTPRequestHandler):
    server_version = "DaDaDoT-demo"
    sys_version = ""

    def log_message(self, fmt, *args):
        # No client IPs, request paths, or other per-visitor activity retained.
        pass

    def send_body(self, status, body, content_type, head=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", POLICY)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Connection", "close")
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def serve(self, head=False):
        path = urlsplit(self.path).path if self.path.startswith("/") else ""
        if path == "/healthz":
            body = json.dumps({"status": "ok", "mode": "SYNTHETIC_OFFLINE", "order_access": False}).encode()
            self.send_body(200, body, "application/json; charset=utf-8", head)
            return
        asset = ASSETS.get(path)
        if not asset:
            self.send_body(404, b"Not found\n", "text/plain; charset=utf-8", head)
            return
        name, mime = asset
        try:
            body = (ROOT / name).read_bytes()
        except OSError:
            self.send_body(503, b"Demo asset unavailable\n", "text/plain; charset=utf-8", head)
            return
        self.send_body(200, body, mime, head)

    def do_GET(self):
        self.serve()

    def do_HEAD(self):
        self.serve(True)

    def reject_write(self):
        self.send_body(405, b"Read-only demo\n", "text/plain; charset=utf-8")

    do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = reject_write

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="127.0.0.1", help="Interface; default is loopback-only")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    with ThreadingHTTPServer((args.bind, args.port), Handler) as server:
        print("DaDa DoT offline dashboard: http://{}:{}".format(*server.server_address), flush=True)
        print("Synthetic fixtures only; no live feed, secrets, or orders.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

if __name__ == "__main__":
    main()
