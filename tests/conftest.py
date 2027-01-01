import json
import os
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ["HUB_WORKER"] = "0"

from hub import agent, db  # noqa: E402

PASSWORD = "a-long-test-password"


def make_xui(path, clients=3, note=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.executescript("CREATE TABLE IF NOT EXISTS inbounds (id INTEGER PRIMARY KEY, remark TEXT);"
                      "CREATE TABLE IF NOT EXISTS client_traffics (id INTEGER PRIMARY KEY, email TEXT);")
    con.execute("INSERT INTO inbounds (remark) VALUES (?)", (note,))
    con.executemany("INSERT INTO client_traffics (email) VALUES (?)", [(f"u{i}",) for i in range(clients)])
    con.commit()
    con.close()
    return path


@pytest.fixture
def server_root(tmp_path, monkeypatch):
    """A folder that looks like a panel server."""
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setenv("AGENT_ROOT", str(root).replace("\\", "/"))
    monkeypatch.setattr(agent, "output", lambda *a, **k: "")
    return root


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DATA", tmp_path / "data")
    db.init()
    db.set_setting("language", "fa")
    return tmp_path / "data"


@pytest.fixture
def client(data):
    from fastapi.testclient import TestClient
    from hub import app as web, security
    web.logins.seen.clear()
    web.codes.seen.clear()
    db.insert("users", username="admin", password=security.hash_password(PASSWORD))
    with TestClient(web.app, headers={"X-Hub": "1"}) as test:
        assert test.post("/api/login", json={"username": "admin", "password": PASSWORD}).status_code == 200
        yield test


@pytest.fixture
def http_server():
    """Starts small fake servers: http_server(function(handler) -> (status, headers, body))."""
    started = []

    def start(answer):
        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def handle_any(self):
                size = int(self.headers.get("Content-Length") or 0)
                self.body = self.rfile.read(size)
                status, headers, body = answer(self)
                if isinstance(body, (dict, list)):
                    body = json.dumps(body).encode()
                self.send_response(status)
                for key, value in headers.items():
                    self.send_header(key, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = handle_any

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        started.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield start
    for server in started:
        server.shutdown()
        server.server_close()


def wait_for(check, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        if result := check():
            return result
        time.sleep(0.05)
    raise AssertionError("it did not happen in time")
