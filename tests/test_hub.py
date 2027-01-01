import json
import re
import sqlite3
import subprocess
import shutil
import tarfile
import time

import pytest
from conftest import PASSWORD, make_xui, wait_for

from hub import agent, db, destinations, panels, security, sources, storage, worker


def add(client, **extra):
    answer = client.post("/api/servers", json={"name": "آلمان ۱", "mode": "agent", "interval_minutes": 5, **extra})
    assert answer.status_code == 201, answer.text
    return answer.json()


def enroll(client, server):
    code = re.search(r"--code (\S+)", server["command"]).group(1)
    answer = client.post("/agent/v2/enroll", json={"code": code, "panels": [{"panel": "xui", "version": "2.8.5", "flavour": "3x-ui"}]})
    assert answer.status_code == 200, answer.text
    return {"Authorization": "Bearer " + answer.json()["token"]}, code


def push(client, auth, archive, run_id, digest=None):
    return client.put("/agent/v2/backup", content=open(archive, "rb").read(), headers={
        **auth, "X-Run-Id": str(run_id), "X-Backup-Sha256": digest or agent.sha256_file(archive)})


@pytest.fixture
def archive(server_root, tmp_path):
    make_xui(server_root / "etc/x-ui/x-ui.db")
    return agent.collect("xui", str(tmp_path / "made"), "2.8.5", "3x-ui")[0]


# ------------------------------------------------------------------ agent flow

def test_agent_from_enrollment_to_download(client, archive, server_root, tmp_path):
    server = add(client)
    auth, code = enroll(client, server)
    assert client.post("/agent/v2/enroll", json={"code": code}).status_code == 403  # once only
    task = client.post("/agent/v2/poll", json={}, headers=auth).json()["task"]
    assert task["panel"] == "auto"
    assert push(client, auth, archive, task["run_id"]).json()["new"] is True
    client.post("/agent/v2/done", json={"run_id": task["run_id"]}, headers=auth)
    assert "task" not in client.post("/agent/v2/poll", json={}, headers=auth).json()

    shown = client.get(f"/api/servers/{server['id']}").json()
    assert shown["status"] == "ok" and shown["backups"] == 1
    backup = client.get("/api/backups").json()["rows"][0]
    assert backup["counts"] == {"inbounds": 1, "clients": 3}
    assert backup["title"] == "3x-ui (ثنایی)" and backup["generation"] == "نسخه قدیم"
    whole = client.get(f"/api/backups/{backup['id']}/download")
    assert whole.status_code == 200 and agent.hashlib.sha256(whole.content).hexdigest() == backup["sha256"]
    only = client.get(f"/api/backups/{backup['id']}/download?part=db")
    assert only.content.startswith(agent.SQLITE_MAGIC)
    assert client.post(f"/api/backups/{backup['id']}/verify").status_code == 200

    # The same data again: nothing new is stored, and the server still counts as healthy.
    client.post(f"/api/servers/{server['id']}/backup")
    task = client.post("/agent/v2/poll", json={}, headers=auth).json()["task"]
    again = agent.collect("xui", str(tmp_path / "again"), "2.8.5", "3x-ui")[0]
    assert push(client, auth, again, task["run_id"]).json()["new"] is False
    client.post("/agent/v2/done", json={"run_id": task["run_id"]}, headers=auth)
    shown = client.get(f"/api/servers/{server['id']}").json()
    assert shown["backups"] == 1 and shown["runs"][0]["status"] == "unchanged"


def test_bad_uploads_are_refused(client, archive, tmp_path):
    auth, _ = enroll(client, add(client))
    run = client.post("/agent/v2/poll", json={}, headers=auth).json()["task"]["run_id"]
    assert push(client, auth, archive, run, digest="0" * 64).status_code == 500
    raw = bytearray(open(archive, "rb").read())
    raw[len(raw) // 2] ^= 0xFF
    bad = tmp_path / "bad.tar.gz"
    bad.write_bytes(raw)
    assert push(client, auth, bad, run).status_code == 422
    assert push(client, auth, archive, 999).status_code == 409
    assert push(client, {"Authorization": "Bearer nope"}, archive, run).status_code == 401
    assert client.get("/api/backups").json()["total"] == 0
    client.post("/agent/v2/done", json={"run_id": run}, headers=auth)
    shown = client.get("/api/servers").json()[0]
    assert shown["status"] == "failing" and "damaged" in shown["last_error"]
    assert not list(storage.folder("tmp").iterdir())


def test_any_damaged_byte_is_a_bad_archive(data, archive, tmp_path):
    """Whatever breaks, the answer is «damaged», never a server error that makes the agent send it again."""
    raw, bad = open(archive, "rb").read(), tmp_path / "bad.tar.gz"
    for at in range(60, len(raw), max(1, len(raw) // 150)):  # the first bytes only hold a file name
        broken = bytearray(raw)
        broken[at] ^= 0xFF
        bad.write_bytes(broken)
        with pytest.raises(storage.BadArchive):
            storage.inspect(bad)


def test_one_agent_cannot_touch_the_run_of_another(client, archive):
    one, _ = enroll(client, add(client))
    two, _ = enroll(client, add(client, name="دو"))
    run = client.post("/agent/v2/poll", json={}, headers=one).json()["task"]["run_id"]
    assert push(client, two, archive, run).status_code == 409
    assert client.post("/agent/v2/done", json={"run_id": run}, headers=two).status_code == 409


@pytest.mark.parametrize("name", ["../../evil", "/etc/passwd", "extra"])
def test_entries_outside_the_manifest_are_refused(data, tmp_path, name):
    target = tmp_path / "evil.tar.gz"
    source = make_xui(tmp_path / "x.db")
    storage.wrap_database("xui", "x-ui.db", str(source), str(target), engine="sqlite")
    with tarfile.open(target) as tar:
        tar.extractall(tmp_path / "e", filter="data")
    with tarfile.open(target, "w:gz") as tar:
        for entry in ("manifest.json", "db/x-ui.db"):
            tar.add(tmp_path / "e" / entry, arcname=entry)
        tar.add(source, arcname=name)
    with pytest.raises(storage.BadArchive, match="unexpected"):
        storage.inspect(target)


# ------------------------------------------------------------------ web panel

def test_every_route_needs_a_login(client):
    from hub.app import app
    client.cookies.clear()
    for route in app.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/") or path in ("/api/login", "/api/logout", "/api/{rest:path}"):
            continue
        for method in route.methods - {"HEAD"}:
            answer = client.request(method, re.sub(r"\{\w+\}", "1", path), json={})
            assert answer.status_code == 401, (method, path, answer.status_code)


def test_login_limits_and_header(client):
    client.cookies.clear()
    assert client.post("/api/login", json={"username": "admin", "password": PASSWORD}, headers={"X-Hub": "0"}).status_code == 403
    for _ in range(6):
        assert client.post("/api/login", json={"username": "admin", "password": "wrong"}).status_code == 422
    assert client.post("/api/login", json={"username": "admin", "password": PASSWORD}).status_code == 429


def test_password_change_closes_other_sessions(client):
    other = security.new_token()
    db.execute("INSERT INTO sessions VALUES (?, 1, ?)", security.token_hash(other), db.now() + 1000)
    assert client.post("/api/password", json={"current": "no", "password": "another-long-one"}).status_code == 422
    assert client.post("/api/password", json={"current": PASSWORD, "password": "another-long-one"}).status_code == 200
    assert client.get("/api/me").status_code == 200
    assert db.value("SELECT COUNT(*) FROM sessions") == 1


def test_secrets_never_come_back(client, monkeypatch):
    monkeypatch.setattr(worker.Worker, "launch", lambda *a: 1)
    server = add(client, mode="ssh", address="1.2.3.4", secrets={"username": "root", "password": "hunter2-x"})
    text = client.get(f"/api/servers/{server['id']}").text
    assert "hunter2-x" not in text and '"secrets_set":["password"]' in text
    assert b"hunter2-x" not in (db.DATA / "hub.db").read_bytes()
    # An empty box keeps the stored password.
    client.patch(f"/api/servers/{server['id']}", json={"secrets": {"username": "ops", "password": ""}})
    stored = security.unseal(db.value("SELECT secrets FROM servers"))
    assert stored["password"] == "hunter2-x" and stored["username"] == "ops"


def test_public_url_cannot_carry_a_command(client):
    for bad in ("https://a.b; rm -rf /", "https://$(id).x", "javascript:1"):
        assert client.patch("/api/settings", json={"public_url": bad}).status_code == 422
    assert client.patch("/api/settings", json={"public_url": "https://hub.example.com/"}).json()["public_url"] == "https://hub.example.com"
    assert "https://hub.example.com/agent/install.sh" in add(client)["command"]


def test_wrong_input_says_which_field(client):
    answer = client.post("/api/servers", json={"name": "x", "mode": "api", "panel": "marzban", "address": "a", "interval_minutes": 5})
    assert answer.status_code == 422 and answer.json()["detail"]["field"] == "panel"


def test_deleting_a_server_removes_its_files(client, archive):
    server = add(client)
    run = worker.start_run(db.one("SELECT * FROM servers"), "manual")
    worker.receive(server, run, archive)
    assert list((db.DATA / "backups").rglob("*.tar.gz"))
    client.delete(f"/api/servers/{server['id']}")
    assert not list((db.DATA / "backups").rglob("*.tar.gz"))
    assert db.value("SELECT COUNT(*) FROM backups") == 0


# ------------------------------------------------------------------ retention, clock

def test_retention_keeps_recent_daily_weekly_and_pinned():
    now = 1_790_000_000
    items = [{"id": i, "pinned": i == 900, "created_at": now - i * 3600} for i in range(1000)]
    keep = storage.keep_ids(items, 24, 14, 8)
    assert set(range(24)) <= keep and 900 in keep
    days = {(now - i * 3600 + 12600) // 86400 for i in keep}
    assert len(days) >= 14
    assert len(keep) <= 24 + 14 + 8 + 1
    assert storage.keep_ids(items[:3], 1, 0, 0) == {0}


def test_failure_is_tried_again_soon_and_told_once(client, monkeypatch):
    told = []
    monkeypatch.setattr(destinations, "alert", told.append)
    server = add(client, interval_minutes=1440)
    for _ in range(3):
        run = worker.start_run(db.one("SELECT * FROM servers"), "schedule")
        worker.add_result(run, error="boom")
        worker.finish_run(run)
    row = db.one("SELECT * FROM servers")
    assert row["next_run_at"] <= db.now() + 600 and worker.status_of(row) == "failing"
    worker.check_alerts()
    worker.check_alerts()
    assert len(told) == 1
    run = worker.start_run(row, "schedule")
    worker.add_result(run, new=True)
    worker.finish_run(run)
    worker.check_alerts()
    assert len(told) == 2 and "دوباره" in told[1]
    assert server["status"] == "waiting"


def test_changing_the_way_in_forgets_the_old_one(client, monkeypatch):
    monkeypatch.setattr("hub.app.clock.launch", lambda *_: 1)
    made = client.post("/api/servers", json={"name": "p", "mode": "api", "panel": "xui", "address": "http://127.0.0.1:1",
                                             "secrets": {"token": "old-token"}, "interval_minutes": 60}).json()
    url = f"/api/servers/{made['id']}"
    client.patch(url, json={"secrets": {"username": "u", "password": "p", "two_factor": ""}})
    assert client.get(url).json()["secrets_set"] == ["password"]
    client.patch(url, json={"secrets": {"token": "", "insecure": True}})  # an empty box keeps what is stored
    assert client.get(url).json()["secrets_set"] == ["password"]


def test_large_bodies_are_refused_before_they_are_read(client):
    assert client.post("/api/login", content=b"x" * (2 << 20)).status_code == 413
    assert client.post("/api/login", content=iter([b"x"])).status_code == 413
    assert client.post("/upload?token=wrong", files={"file": b"x"}).status_code == 403


def test_days_show_what_happened(data):
    ident = db.insert("servers", name="s", mode="ssh", interval_minutes=60, created_at=1)
    assert storage.days_of(ident) == ["none"] * 14
    for ago, status in ((0, "ok"), (0, "failed"), (1, "unchanged"), (2, "failed"), (20, "ok")):
        db.insert("runs", server_id=ident, cause="schedule", status=status, started_at=db.now() - ago * 86400)
    assert storage.days_of(ident) == ["none"] * 11 + ["failed", "ok", "mixed"]
    assert [(day["ok"], day["failed"]) for day in storage.series()[-3:]] == [(0, 1), (1, 0), (1, 1)]
    db.insert("runs", server_id=ident, cause="schedule", status="running", started_at=db.now() - 3 * 86400)
    assert storage.days_of(ident)[-4] == "none"
    db.execute("UPDATE runs SET status = 'ok' WHERE status = 'running'")
    assert storage.days_of(ident)[-4] == "ok"


def test_low_disk_is_told_once(data, monkeypatch):
    told, disk = [], {"free": 1 << 30, "total": 100 << 30, "backups": 0}
    monkeypatch.setattr(destinations, "alert", told.append)
    monkeypatch.setattr(storage, "usage", lambda: disk)
    worker.check_disk()
    worker.check_disk()
    assert len(told) == 1
    disk["free"] = 50 << 30
    worker.check_disk()
    disk["free"] = 1 << 30
    worker.check_disk()
    assert len(told) == 2


def test_web_files_are_packed_and_never_leave_their_folder(client):
    page = client.get("/servers/3")
    assert page.status_code == 200 and "sha256-" in page.headers["content-security-policy"]
    script = re.search(r'src="(/assets/[^"]+\.js)"', page.text).group(1)
    assert client.get(script).headers["content-encoding"] == "gzip"
    assert "content-encoding" not in client.get(script, headers={"Accept-Encoding": "identity"}).headers
    assert client.get("/assets/none.js").status_code == 404
    assert "DECRYPT_COMMAND" not in client.get("/..%2fsecurity.py").text


def test_schedule_does_not_drift_or_pile_up(data):
    ident = db.insert("servers", name="a", mode="ssh", interval_minutes=10, created_at=db.now(), next_run_at=db.now() - 7)
    worker.start_run(db.one("SELECT * FROM servers WHERE id = ?", ident), "schedule")
    assert abs(db.value("SELECT next_run_at FROM servers") - (db.now() + 593)) <= 1
    db.update("servers", ident, next_run_at=db.now() - 90000)  # the hub was off for a day
    worker.start_run(db.one("SELECT * FROM servers WHERE id = ?", ident), "schedule")
    assert abs(db.value("SELECT next_run_at FROM servers") - (db.now() + 600)) <= 1


def test_jalali():
    assert destinations.jalali(1_774_038_600) == "1405/01/01 00:00"
    assert destinations.jalali(1_798_761_600) == "1405/10/11 03:30"


# ------------------------------------------------------------------ Bale

class FakeBale:
    def __init__(self, fail=()):
        self.sent, self.messages, self.fail = [], [], list(fail)

    def __call__(self, request):
        method = request.path.rsplit("/", 1)[1]
        if "/botBAD" in request.path:
            return 401, {}, {"ok": False, "error_code": 401, "description": "Unauthorized"}
        if method == "getMe":
            return 200, {}, {"ok": True, "result": {"username": "mybot"}}
        if method == "getUpdates":
            return 200, {}, {"ok": True, "result": [
                {"update_id": 1, "message": {"chat": {"id": 42, "first_name": "عماد", "type": "private"}}},
                {"update_id": 2, "message": {"chat": {"id": -7, "title": "بکاپ‌ها", "type": "group"}}}]}
        if self.fail:
            answer = self.fail.pop(0)
            if answer:
                return answer
        if method == "sendMessage":
            self.messages.append(request.body)
        else:
            name = re.search(rb'filename="([^"]+)"', request.body).group(1).decode()
            head = request.body.index(b"\r\n\r\n", request.body.index(b'name="document"')) + 4
            self.sent.append((name, request.body[head:request.body.rindex(b"\r\n--")], request.body))
        return 200, {}, {"ok": True, "result": {"message_id": 1}}


@pytest.fixture
def bale(http_server, monkeypatch):
    fake = FakeBale()
    monkeypatch.setenv("HUB_BALE_API", http_server(fake))
    return fake


def add_bale(client, **extra):
    return client.post("/api/destinations", json={
        "kind": "bale", "name": "بله", "token": "123456:abcdefghij", "chat_id": "42", "every_minutes": 60,
        "archive_password": "archive-password-1", **extra})


def deliver_all():
    worker.plan_deliveries()
    for row in db.rows("SELECT * FROM deliveries WHERE status = 'pending' AND next_try_at <= ?", db.now()):
        worker.deliver(row)


def saved(client, archive):
    server = add(client)
    run = worker.start_run(db.one("SELECT * FROM servers WHERE id = ?", server["id"]), "manual")
    ident, _ = worker.receive(server, run, archive)
    worker.finish_run(run)
    return server, ident


def test_bale_gets_an_encrypted_discreet_file_that_openssl_opens(client, bale, archive, tmp_path):
    assert client.post("/api/destinations/discover", json={"kind": "bale", "token": "123456:abcdefghij"}).json()["chats"][0]["id"] == "-7"
    assert add_bale(client).status_code == 201
    _, ident = saved(client, archive)
    deliver_all()
    name, body, whole = bale.sent[0]
    assert name.endswith(".tar.gz.enc") and "xui" not in name
    assert "3x-ui".encode() not in whole[:whole.index(b'name="document"')]
    assert body.startswith(b"Salted__")
    assert client.get("/api/backups").json()["rows"][0]["deliveries"][0]["status"] == "ok"
    assert not list(storage.folder("outbox").iterdir())
    openssl = shutil.which("openssl") or pytest.skip("no openssl")
    (tmp_path / "a.enc").write_bytes(body)
    swap = {"FILE.enc": str(tmp_path / "a.enc"), "FILE.tar.gz": str(tmp_path / "a.tgz")}
    command = [swap.get(word, word) for word in security.DECRYPT_COMMAND.replace("FILE.tar.gz.enc", "FILE.enc").split()]
    subprocess.run([openssl, *command[1:], "-pass", "pass:archive-password-1"], check=True, capture_output=True)
    assert (tmp_path / "a.tgz").read_bytes() == storage.backup_path(db.one("SELECT * FROM backups WHERE id = ?", ident)).read_bytes()


def test_large_backup_goes_in_parts_and_resumes(client, bale, archive, tmp_path, monkeypatch):
    monkeypatch.setattr(destinations, "PART_SIZE", 150)
    monkeypatch.setattr(destinations.time, "sleep", lambda _: None)
    add_bale(client)
    saved(client, archive)
    bale.fail = [None, None, (429, {}, {"ok": False, "error_code": 429, "parameters": {"retry_after": 5}})]
    deliver_all()
    row = db.one("SELECT * FROM deliveries")
    assert row["status"] == "pending" and row["parts_done"] == 2 and row["attempts"] == 0
    assert row["next_try_at"] > db.now()
    db.update("deliveries", row["id"], next_try_at=0)
    deliver_all()
    row = db.one("SELECT * FROM deliveries")
    assert row["status"] == "ok" and row["parts_done"] == row["parts_total"] == len(bale.sent) > 2
    joined = b"".join(body for _, body, _ in sorted(bale.sent))
    digest = agent.hashlib.sha256(joined).hexdigest()
    assert digest.encode() in bale.sent[-1][2]


def test_destination_has_its_own_pace(client, bale, archive, server_root, tmp_path):
    add_bale(client)
    server, _ = saved(client, archive)
    deliver_all()
    for number in range(2):
        make_xui(server_root / "etc/x-ui/x-ui.db", note=str(number))
        run = worker.start_run(db.one("SELECT * FROM servers"), "manual")
        worker.receive(server, run, agent.collect("xui", str(tmp_path / f"n{number}"))[0])
        worker.finish_run(run)
        deliver_all()
    assert len(bale.sent) == 1  # three backups on the hub, one an hour in Bale
    db.execute("UPDATE deliveries SET created_at = created_at - 3600")
    deliver_all()
    assert len(bale.sent) == 2
    newest = db.value("SELECT MAX(id) FROM backups")
    assert db.value("SELECT backup_id FROM deliveries ORDER BY id DESC") == newest


def test_wrong_token_stops_and_is_shown_without_the_token(client, bale, archive):
    add_bale(client)
    saved(client, archive)
    db.update("destinations", 1, secrets=security.seal({"token": "BAD-token-123"}))
    deliver_all()
    row = db.one("SELECT * FROM deliveries")
    assert row["status"] == "failed" and "BAD-token" not in row["error"]
    assert client.post("/api/destinations/1/test").status_code == 400


def test_destination_rules(client, bale):
    assert add_bale(client, archive_password="").json()["detail"]["field"] == "archive_password"
    assert add_bale(client, proxy="nonsense").json()["detail"]["field"] == "proxy"
    assert add_bale(client, token="BADxxxxxxxxx").status_code == 400
    assert client.get("/api/destinations").json() == []


# ------------------------------------------------------------------ panel APIs

def panel(generation, database):
    def answer(request):
        path, cookie = request.path, request.headers.get("Cookie", "")
        if not path.startswith("/secret"):
            return 404, {}, b""
        path = path[7:]
        if generation == "new" and path == "/csrf-token":
            return 200, {"Set-Cookie": "s=0; Path=/"}, {"success": True, "obj": "tok"}
        if path == "/login":
            good = b"password=pw" in request.body and (generation != "new" or request.headers.get("X-CSRF-Token") == "tok")
            return 200, {"Set-Cookie": "s=1; Path=/"} if good else {}, {"success": good}
        routes = {"new": "/panel/api/server/getDb", "mid": "/panel/api/server/getDb", "old": "/server/getDb",
                  "ali": "/xui/API/server/getDb"}
        if path == routes[generation] and ("s=1" in cookie or request.headers.get("Authorization") == "Bearer good"):
            return 200, {}, database
        return (200, {}, b"<html>login</html>") if generation == "old" else (404, {}, b"")
    return answer


@pytest.mark.parametrize("generation, secrets, label", [
    ("old", {"username": "a", "password": "pw"}, "نسخه قدیم"), ("mid", {"username": "a", "password": "pw"}, "نسخه قدیم"),
    ("new", {"username": "a", "password": "pw"}, "نسخه جدید"), ("new", {"token": "good"}, "نسخه جدید"),
    ("ali", {"username": "a", "password": "pw"}, "")])
def test_xui_api_old_and_new(data, http_server, tmp_path, generation, secrets, label):
    url = http_server(panel(generation, make_xui(tmp_path / "x.db").read_bytes())) + "/secret/"
    _, archive = sources.api_collect({"address": url, "panel": "xui"}, secrets, str(tmp_path))
    manifest, counts = storage.inspect(archive)
    assert counts["clients"] == 3
    assert panels.describe("xui", manifest["flavour"], manifest["panel_version"])["generation"] == label


def test_api_says_what_is_wrong(data, http_server, tmp_path):
    url = http_server(panel("new", b""))
    for address, secrets, message in ((url + "/secret", {"username": "a", "password": "no"}, "قبول نکرد"),
                                      (url, {"username": "a", "password": "pw"}, "مسیر مخفی"),
                                      ("http://127.0.0.1:9", {"token": "x"}, "جواب نداد")):
        with pytest.raises(sources.SourceError, match=message):
            sources.api_collect({"address": address, "panel": "xui"}, secrets, str(tmp_path))


# ------------------------------------------------------------------ the old version

def test_old_clients_go_on_working(client, tmp_path):
    db.set_setting("legacy_token_hash", security.token_hash("oldtoken"))
    raw = make_xui(tmp_path / "x.db").read_bytes()

    def upload(token="oldtoken", body=raw):
        return client.post(f"/upload?token={token}", data={"server_ip": "5.6.7.8"}, files={"file": ("a.db", body)})
    assert upload().status_code == 403  # off until it is switched on
    db.set_setting("legacy_enabled", True)
    assert upload("bad").status_code == 403
    assert '"ok":true' in upload().text  # the old script greps for exactly this
    assert upload(body=b"x" * 500).status_code == 400
    shown = client.get("/api/servers").json()[0]
    assert shown["mode"] == "legacy" and shown["backups"] == 1
    # Moving the server to the new agent keeps its history, and the old client is then ignored.
    auth, _ = enroll(client, client.post(f"/api/servers/{shown['id']}/enroll").json())
    assert client.post("/agent/v2/poll", json={}, headers=auth).json()["task"]
    assert upload().json()["ignored"] is True


def test_migration_from_version_3(data, tmp_path, capsys):
    from hub.__main__ import migrate
    old = tmp_path / "old/data"
    (old / "backups").mkdir(parents=True)
    (old / "config.json").write_text(json.dumps({"upload_token": "t", "servers": [{"ip": "1.1.1.1", "name": "یک"}]}))
    for number, stamp in enumerate(("20260101_120000", "20260102_120000")):
        make_xui(old / f"backups/backup__1_1_1_1__{stamp}.db", note=str(number))
    (old / "backups/backup__2_2_2_2__20260101_120000.db").write_bytes(b"broken" * 50)
    migrate(tmp_path / "old")
    migrate(tmp_path / "old")
    assert db.value("SELECT COUNT(*) FROM backups") == 2
    assert db.one("SELECT name FROM servers WHERE address = '1.1.1.1'")["name"] == "یک"
    assert "damaged" in capsys.readouterr().out
    assert len(list((old / "backups").iterdir())) == 3
