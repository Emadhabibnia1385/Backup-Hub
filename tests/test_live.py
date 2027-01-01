"""The real pieces against each other: a TLS hub with its clock on, the agent's own HTTP client, and an SSH server."""
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import paramiko
import pytest
from conftest import PASSWORD, make_xui, wait_for

from hub import agent, config, db, security, sources, storage, worker


@pytest.fixture
def live(data, monkeypatch):
    import uvicorn
    from hub import app as web
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config.save(port=port, tls="self")
    db.insert("users", username="admin", password=security.hash_password(PASSWORD))
    monkeypatch.setenv("HUB_WORKER", "0")
    cert, key = config.certificate()
    server = uvicorn.Server(uvicorn.Config(web.app, host="127.0.0.1", port=port, ssl_certfile=cert, ssl_keyfile=key, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    wait_for(lambda: server.started)
    yield f"https://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(10)


def test_agent_over_pinned_tls(live, server_root, tmp_path, monkeypatch):
    import httpx
    make_xui(server_root / "etc/x-ui/x-ui.db")
    web = httpx.Client(base_url=live, verify=False, headers={"X-Hub": "1"})
    assert web.post("/api/login", json={"username": "admin", "password": PASSWORD}).status_code == 200
    made = web.post("/api/servers", json={"name": "s", "mode": "agent", "interval_minutes": 1}).json()
    words = made["command"].split()
    code, pin = words[words.index("--code") + 1], words[words.index("--pin") + 1]
    monkeypatch.setattr(agent, "CONFIG_PATH", str(tmp_path / "agent.json"))

    with pytest.raises(OSError, match="certificate"):
        agent.enroll(live, code, "0" * 64)
    agent.enroll(live, code, pin)
    hub = agent.HubClient(json.loads((tmp_path / "agent.json").read_text()))
    task = hub.post_json("/agent/v2/poll", {"panels": agent.detect()})["task"]
    agent.handle_task(hub, task)
    shown = web.get(f"/api/servers/{made['id']}").json()
    assert shown["status"] == "ok" and shown["backups"] == 1, shown

    curl = shutil.which("curl")
    if curl:  # the exact download the operator pastes
        pinned = made["command"].split("'")[1]
        base = [curl, "-fsSk", "--ssl-no-revoke"] if os.name == "nt" else [curl, "-fsSk"]
        good = subprocess.run([*base, "--pinnedpubkey", pinned, live + "/agent/install.sh"], capture_output=True)
        if good.returncode != 2:
            assert good.returncode == 0 and good.stdout.startswith(b"#!/usr/bin/env bash"), good.stderr
            wrong = subprocess.run([*base, "--pinnedpubkey", "sha256//" + "A" * 43 + "=", live + "/agent/install.sh"], capture_output=True)
            assert wrong.returncode != 0
    web.close()


BASH = next((p for p in (r"C:\Program Files\Git\bin\bash.exe", "/bin/bash") if os.path.exists(p)), None)


class Shell(paramiko.ServerInterface):
    """Runs what a client asks in bash, as sshd does."""

    def get_allowed_auths(self, username):
        return "password"

    def check_auth_password(self, username, password):
        return paramiko.AUTH_SUCCESSFUL if password == "right" else paramiko.AUTH_FAILED

    def check_channel_request(self, kind, chanid):
        return paramiko.OPEN_SUCCEEDED

    def check_channel_exec_request(self, channel, command):
        threading.Thread(target=self.serve, args=(channel, command.decode()), daemon=True).start()
        return True

    def serve(self, channel, command):
        body = bytearray()
        while block := channel.recv(65536):
            body += block
        python = sys.executable.replace("\\", "/")
        done = subprocess.run([BASH, "-c", f'python3() {{ "{python}" "$@"; }}; {command}'], input=bytes(body), capture_output=True)
        channel.sendall(done.stdout)
        channel.sendall_stderr(done.stderr)
        channel.send_exit_status(done.returncode)
        channel.close()


@pytest.fixture
def sshd():
    if not BASH:
        pytest.skip("no bash")
    listener = socket.create_server(("127.0.0.1", 0))
    state = {"key": paramiko.ECDSAKey.generate()}

    def accept():
        while True:
            try:
                link, _ = listener.accept()
            except OSError:
                return
            transport = paramiko.Transport(link)
            transport.add_server_key(state["key"])
            try:
                transport.start_server(server=Shell())
            except (paramiko.SSHException, EOFError):
                pass
    threading.Thread(target=accept, daemon=True).start()
    state["address"] = f"127.0.0.1:{listener.getsockname()[1]}"
    yield state
    listener.close()


def test_ssh_backup_end_to_end(data, sshd, server_root, monkeypatch):
    remote = Path(__file__).parent.parent / ".pytest_cache" / "remote"  # a path with no space on every machine
    remote.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(sources, "REMOTE_TMP", remote.as_posix())
    make_xui(server_root / "etc/x-ui/x-ui.db")
    found, _ = sources.ssh_detect(sshd["address"], {"password": "right"})
    assert [item["panel"] for item in found] == ["xui"]
    with pytest.raises(sources.SourceError, match="درست نیست"):
        sources.ssh_detect(sshd["address"], {"password": "wrong"})

    ident = db.insert("servers", name="s", mode="ssh", address=sshd["address"], interval_minutes=5,
                      secrets=security.seal({"password": "right"}), created_at=db.now())
    clock = worker.Worker()
    clock.schedule()
    row = wait_for(lambda: db.one("SELECT * FROM runs WHERE status != 'running'"), 60)
    assert row["status"] == "ok", row["error"]
    server = db.one("SELECT * FROM servers WHERE id = ?", ident)
    assert server["host_key"].startswith("SHA256:") and server["last_ok_at"]
    assert db.value("SELECT COUNT(*) FROM backups") == 1

    sshd["key"] = paramiko.ECDSAKey.generate()  # another machine answers now
    db.update("servers", ident, next_run_at=0)
    clock.schedule()
    row = wait_for(lambda: db.one("SELECT * FROM runs WHERE id > ? AND status != 'running'", row["id"]), 60)
    assert row["status"] == "failed" and "کلید SSH" in row["error"]
    clock.close()
    assert not list(remote.iterdir())
