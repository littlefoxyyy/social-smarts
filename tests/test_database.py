"""The D1 client, through real HTTP requests to a local stand-in."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from insights.database import D1, DatabaseError


@pytest.fixture
def d1():
    class Handler(BaseHTTPRequestHandler):
        status, reply, seen = 200, {}, []

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.seen.append((self.path, self.headers["Authorization"], body))
            self.send_response(self.status)
            self.end_headers()
            self.wfile.write(self.reply if isinstance(self.reply, bytes) else json.dumps(self.reply).encode())

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    database = D1("account", "database", "token")
    assert database.address == "https://api.cloudflare.com/client/v4/accounts/account/d1/database/database/query"
    database.address = f"http://127.0.0.1:{server.server_port}/query"
    yield database, Handler
    server.shutdown()
    server.server_close()


def test_query_sends_values_apart_from_sql(d1):
    database, handler = d1
    handler.reply = {"success": True, "errors": [], "result": [{"success": True, "results": [{"id": "a"}], "meta": {}}]}
    assert database.query("SELECT id FROM t WHERE x = ?", "'; DROP TABLE t") == [{"id": "a"}]
    assert handler.seen == [("/query", "Bearer token", {"sql": "SELECT id FROM t WHERE x = ?", "params": ["'; DROP TABLE t"]})]


@pytest.mark.parametrize("status, reply, message", [
    (403, {"success": False, "errors": [{"code": 10000, "message": "Authentication error"}]}, "Authentication error"),
    (500, b"<html>", "HTTP 500"), (200, b"<html>", "D1"), (200, {"success": False, "errors": ["no"]}, "no"),
])
def test_refusals_say_why_without_the_token(d1, status, reply, message):
    database, handler = d1
    handler.status, handler.reply = status, reply
    with pytest.raises(DatabaseError, match=message) as error:
        database.query("SELECT 1")
    assert "token" not in str(error.value)
