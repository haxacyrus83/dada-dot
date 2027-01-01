import json
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

from server import Handler

class DashboardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def req(self, method, path):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            conn.request(method, path)
            r = conn.getresponse()
            return r.status, dict(r.getheaders()), r.read()
        finally:
            conn.close()

    def test_index(self):
        status, headers, body = self.req("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"OFFLINE / SYNTHETIC", body)
        self.assertIn(b"not real prices", body)
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")

    def test_health(self):
        status, _, body = self.req("GET", "/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"status":"ok","mode":"SYNTHETIC_OFFLINE","order_access":False})

    def test_assets_and_fixture(self):
        for path in ("/style.css", "/app.js", "/fixture.json"):
            self.assertEqual(self.req("GET",path)[0], 200)
        data = json.loads(self.req("GET","/fixture.json")[2])
        self.assertEqual(data["mode"],"SYNTHETIC_OFFLINE")
        self.assertFalse(data["order_access"])
        for sample in data["snapshots"]:
            self.assertEqual(len(sample["markets"]), 9)
            self.assertEqual(len(sample["roles"]), 5)
            self.assertTrue(all(99 <= x["index"] <= 101 for x in sample["markets"]))
            self.assertTrue(all(x["resolved"]+x["uncertain"] <= x["hypotheses"] for x in sample["roles"]))

    def test_no_traversal_or_private_files(self):
        for path in ("/../server.py", "/%2e%2e/server.py", "/server.py", "/README.md", "/.env", "/web/", "//../server.py"):
            self.assertEqual(self.req("GET", path)[0], 404)

    def test_read_only(self):
        for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
            self.assertEqual(self.req(method, "/healthz")[0], 405)

    def test_head(self):
        status, headers, body = self.req("HEAD", "/fixture.json")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")
        self.assertGreater(int(headers["Content-Length"]), 0)

    def test_frontend_no_external_transport(self):
        web = Path(__file__).parent / "web"
        for name in ("index.html","style.css","app.js"):
            text=(web/name).read_text()
            self.assertNotIn("https://", text)
            self.assertNotIn("http://", text)
            self.assertNotIn("WebSocket", text)
            self.assertNotIn("localStorage", text)
        self.assertEqual((web/"app.js").read_text().count("fetch("), 1)

if __name__ == "__main__":
    unittest.main()
