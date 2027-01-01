import json
import sqlite3
import subprocess
import tarfile

import pytest
from conftest import make_xui

from hub import agent


def names(archive):
    with tarfile.open(archive) as tar:
        return [m.name for m in tar.getmembers()]


def put(root, path, text="x"):
    target = root / path.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(text if isinstance(text, bytes) else text.encode())
    return target


def test_xui_backup_holds_rows_still_in_the_wal(server_root, tmp_path):
    path = make_xui(server_root / "etc/x-ui/x-ui.db", clients=2)
    live = sqlite3.connect(path)
    live.execute("PRAGMA journal_mode=WAL")
    live.execute("PRAGMA wal_autocheckpoint=0")
    live.execute("INSERT INTO client_traffics (email) VALUES ('only-in-wal')")
    live.commit()
    put(server_root, "/root/cert/a/privkey.pem", "KEY")
    archive, manifest = agent.collect("xui", str(tmp_path / "out"))
    assert names(archive) == ["manifest.json", "db/x-ui.db", "files/root/cert/a/privkey.pem"]
    with tarfile.open(archive) as tar:
        tar.extractall(tmp_path / "x", filter="data")
    con = sqlite3.connect(tmp_path / "x/db/x-ui.db")
    assert con.execute("SELECT COUNT(*) FROM client_traffics").fetchone()[0] == 3
    con.close()
    live.close()
    assert manifest["engine"] == "sqlite"


def test_same_data_gives_the_same_content_hash(server_root, tmp_path):
    make_xui(server_root / "etc/x-ui/x-ui.db")
    one = agent.collect("xui", str(tmp_path / "a"))[1]["content_hash"]
    assert agent.collect("xui", str(tmp_path / "b"))[1]["content_hash"] == one


def test_marzban_sqlite_is_dumped_once_and_logs_are_left_out(server_root, tmp_path):
    make_xui(server_root / "var/lib/marzban/db.sqlite3")
    put(server_root, "/opt/marzban/.env", 'SQLALCHEMY_DATABASE_URL = "sqlite:////var/lib/marzban/db.sqlite3"  # x\n')
    put(server_root, "/var/lib/marzban/xray_config.json", "{}")
    put(server_root, "/var/lib/marzban/mysql/ibdata1")
    put(server_root, "/var/lib/marzban/access.log")
    got = names(agent.collect("marzban", str(tmp_path / "o"))[0])
    assert got == ["manifest.json", "db/db.sqlite3", "files/opt/marzban/.env", "files/var/lib/marzban/xray_config.json"]


@pytest.mark.parametrize("url, want", [
    ("sqlite:////var/lib/x/db.sqlite3", {"engine": "sqlite", "path": "/var/lib/x/db.sqlite3"}),
    ("sqlite+aiosqlite:////var/lib/x/db.sqlite3?timeout=3", {"engine": "sqlite", "path": "/var/lib/x/db.sqlite3"}),
    ("mysql+asyncmy://u:p%40ss@127.0.0.1:3306/pg", {"engine": "mysql", "user": "u", "password": "p@ss",
                                                      "host": "127.0.0.1", "port": 3306, "name": "pg"}),
    ("postgresql+asyncpg://u:p@db:6432/pg?x=1", {"engine": "postgresql", "user": "u", "password": "p", "host": "db",
                                                  "port": 6432, "name": "pg"}),
])
def test_database_urls(url, want):
    assert agent.parse_db_url(url) == want


def test_libpq_dsn():
    db = agent.parse_pg_dsn("host=10.0.0.1 port=5433 user=xui password='a b' dbname=panel sslmode=disable")
    assert (db["host"], db["port"], db["user"], db["password"], db["name"]) == ("10.0.0.1", "5433", "xui", "a b", "panel")


class Docker:
    """Stands in for docker: answers by the command, and remembers what it was asked."""

    def __init__(self, dumps):
        self.dumps, self.calls = list(dumps), []

    def __call__(self, cmd, env=None, stdout=None, timeout=0):
        self.calls.append((cmd, env or {}))
        code, body, err = self.dumps.pop(0)
        stdout.write(body)
        return subprocess.CompletedProcess(cmd, code, b"", err)


PS = ("aaa\tpasarguard/panel:v5.6.0\tpanel\t/opt/pasarguard\tpasarguard\n"
      "bbb\tedoburu/pgbouncer:latest\tpgb\t/opt/pasarguard\tpgbouncer\n"
      "ccc\ttimescale/timescaledb:latest-pg17\tts\t/opt/pasarguard\ttimescaledb\n"
      "ddd\tpostgres:16\tother\t/opt/other\tdb")


def pasarguard(root, url):
    put(root, "/opt/pasarguard/.env", f'SQLALCHEMY_DATABASE_URL="{url}"\n')


def test_pasarguard_timescale_takes_its_own_container(server_root, tmp_path, monkeypatch):
    pasarguard(server_root, "postgresql+asyncpg://pg:secret@127.0.0.1:6432/pasarguard")
    docker = Docker([(1, b"", b"role missing"), (0, b"PGDMP....", b"")])
    monkeypatch.setattr(agent, "run", docker)
    monkeypatch.setattr(agent, "output", lambda *a, **k: PS)
    archive, manifest = agent.collect("pasarguard", str(tmp_path / "o"), version="5.6.0")
    assert "db/db.dump" in names(archive) and manifest["engine"] == "postgresql"
    assert all("ccc" in cmd for cmd, _ in docker.calls)
    assert not any("secret" in part for cmd, _ in docker.calls for part in cmd)
    assert docker.calls[1][1] == {"PGPASSWORD": "secret"}


@pytest.mark.parametrize("dumps, message", [
    ([(0, b"CREATE TABLE users", b"")], "not complete"),
    ([(2, b"", b"Access denied"), (2, b"", b"Access denied for user")], "Access denied for user"),
])
def test_bad_mysql_dump_is_never_a_backup(server_root, tmp_path, monkeypatch, dumps, message):
    pasarguard(server_root, "mysql+asyncmy://u:p@127.0.0.1/pasarguard")
    monkeypatch.setattr(agent, "run", Docker(dumps))
    monkeypatch.setattr(agent, "output", lambda *a, **k: "eee\tmariadb:lts\tdb\t/opt/pasarguard\tmariadb")
    with pytest.raises(agent.BackupError, match=message):
        agent.collect("pasarguard", str(tmp_path / "o"))


def test_foreign_database_containers_are_refused(monkeypatch):
    monkeypatch.setattr(agent, "output", lambda *a, **k: "a\tmysql:8\tx\t/opt/a\tdb\nb\tmysql:8\ty\t/opt/b\tdb")
    with pytest.raises(agent.BackupError, match="none belongs"):
        agent.find_db_container("mysql", "/opt/marzban")


def test_marzban_version_is_not_read_from_its_node(monkeypatch):
    monkeypatch.setattr(agent, "output", lambda cmd, **k: "a gozargah/marzban-node:v9.9\nb gozargah/marzban:v0.8.4")
    assert agent.image_version("marzban") == "v0.8.4"


def test_damaged_database_is_refused(server_root, tmp_path):
    path = make_xui(server_root / "etc/x-ui/x-ui.db", clients=4000)
    raw = bytearray(path.read_bytes())
    raw[8192:40000] = b"\xff" * (40000 - 8192)
    path.write_bytes(raw)
    with pytest.raises(agent.BackupError):
        agent.collect("xui", str(tmp_path / "o"))


def test_auto_goes_on_after_one_panel_fails(server_root, tmp_path):
    make_xui(server_root / "etc/x-ui/x-ui.db")
    put(server_root, "/opt/marzban/.env", "SQLALCHEMY_DATABASE_URL=sqlite:////var/lib/marzban/missing.sqlite3")
    got = {panel: error for panel, _, _, error in agent.backup_selected("auto", str(tmp_path / "o"))}
    assert got["xui"] == "" and "not found" in got["marzban"]


def test_custom_paths(server_root, tmp_path):
    put(server_root, "/etc/mything/conf.json", "{}")
    archive, _ = agent.collect("custom", str(tmp_path / "o"), custom_paths=["/etc/mything"])
    assert names(archive) == ["manifest.json", "files/etc/mything/conf.json"]
    with pytest.raises(agent.BackupError, match="nothing"):
        agent.collect("custom", str(tmp_path / "o"), custom_paths=["/etc/none"])


def test_every_panel_is_described(data):
    from hub import panels
    assert {item["id"] for item in panels.catalog()} == set(agent.PANELS)
    assert all(panels.restore_steps(panel) for panel in agent.PANELS)
    json.dumps(agent.PANELS)
