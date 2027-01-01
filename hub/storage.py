"""Archives: checked when they arrive, filed per server and panel, thinned out by age."""
import gzip
import json
import os
import shutil
import sqlite3
import tarfile
import tempfile
import zlib
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from . import agent, db

TEHRAN = timezone(timedelta(hours=3, minutes=30))  # no summer time since 2022
MAX_MANIFEST = 8 << 20
COUNTS = {  # table -> what the web panel calls it
    "inbounds": "inbounds", "client_traffics": "clients", "clients": "clients", "users": "users", "nodes": "nodes",
}
PANELS_WITH_COUNTS = {"xui": ("inbounds", "client_traffics"), "sui": ("inbounds", "clients"),
                      "marzban": ("users", "nodes"), "marzneshin": ("users", "nodes"),
                      "pasarguard": ("users", "nodes"), "rebecca": ("users", "nodes")}


class BadArchive(Exception):
    pass


def folder(name):
    path = db.DATA / name
    path.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def workdir():
    path = tempfile.mkdtemp(dir=folder("tmp"))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def backup_path(backup):
    return db.DATA / "backups" / backup["path"]


def inspect(archive):
    """Opens the archive, compares every checksum with the manifest and checks the database itself."""
    counts = {}
    try:
        # tarfile stops before gzip's own checksum, and `tar -xzf` on the day of the restore would not.
        with gzip.open(archive) as whole:
            while whole.read(1 << 20):
                pass
        with workdir() as work, tarfile.open(archive, "r:gz") as tar:
            first = tar.next()
            if first is None or first.name != "manifest.json" or first.size > MAX_MANIFEST:
                raise BadArchive("the archive has no manifest")
            manifest = json.loads(tar.extractfile(first).read())
            panel = manifest["panel"]
            if panel not in agent.PANELS:
                raise BadArchive("unknown panel")
            expected = {item["name"]: item for item in manifest["files"]}
            seen = set()
            while (member := tar.next()) is not None:
                item = expected.get(member.name)
                if item is None or not member.isreg() or member.name in seen:
                    raise BadArchive("unexpected entry in the archive")
                seen.add(member.name)
                # Written under a name of ours: a path from the archive never reaches the disk.
                target = os.path.join(work, "member")
                with tar.extractfile(member) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                if agent.sha256_file(target) != item["sha256"]:
                    raise BadArchive(f"checksum of {member.name} does not match")
                if member.name.startswith("db/"):
                    counts.update(check_database(panel, member.name, target))
                os.remove(target)
            if seen != set(expected):
                raise BadArchive("the archive is not complete")
            if agent.PANELS[panel]["db"] and not any(name.startswith("db/") for name in seen):
                raise BadArchive("the archive has no database")
    except (tarfile.TarError, zlib.error, EOFError, OSError, ValueError, KeyError, TypeError, agent.BackupError) as error:
        raise BadArchive(f"the archive is damaged: {error}") from None
    return manifest, counts


def check_database(panel, name, path):
    if name.endswith(".dump"):
        agent.check_pg_dump(path)
    elif name.endswith(".sql"):
        agent.check_mysql_dump(path)
    elif name.endswith((".db", ".sqlite", ".sqlite3")):
        con = sqlite3.connect(path)
        try:
            if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise BadArchive("the database is damaged")
            tables = {row[0] for row in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            if not tables:
                raise BadArchive("the database is empty")
            return {COUNTS[table]: con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
                    for table in PANELS_WITH_COUNTS.get(panel, ()) if table in tables}
        except sqlite3.Error as error:
            raise BadArchive(f"the database is damaged: {error}") from None
        finally:
            con.close()
    return {}


def save(server_id, run_id, archive):
    """Files a checked archive. Returns (backup id, True when it is new)."""
    manifest, counts = inspect(archive)
    panel, at = manifest["panel"], db.now()
    last = db.one("SELECT id, content_hash, path FROM backups WHERE server_id = ? AND panel = ? "
                  "ORDER BY id DESC LIMIT 1", server_id, panel)
    if last and last["content_hash"] == manifest["content_hash"] and backup_path(last).exists():
        db.update("backups", last["id"], checked_at=at)
        return last["id"], False
    size, digest = os.path.getsize(archive), agent.sha256_file(archive)
    with db.tx():
        ident = db.insert(
            "backups", server_id=server_id, run_id=run_id, panel=panel, flavour=str(manifest.get("flavour", ""))[:40],
            panel_version=str(manifest.get("panel_version", ""))[:40], engine=str(manifest.get("engine", ""))[:20],
            path="", size=size, sha256=digest, content_hash=manifest["content_hash"], counts=json.dumps(counts),
            notes=json.dumps([str(note)[:300] for note in manifest.get("notes", [])][:50]),
            checked_at=at, created_at=at)
        stamp = datetime.fromtimestamp(at, TEHRAN).strftime("%Y%m%d-%H%M%S")
        relative = f"{server_id}/{panel}-{stamp}-{ident}.tar.gz"
        target = db.DATA / "backups" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(archive, target)
        os.chmod(target, 0o600)
        db.update("backups", ident, path=relative)
    prune(server_id, panel)
    return ident, True


def wrap_database(panel, name, source, target, **extra):
    """Puts a bare database file (from a panel's API or an old client) into the common archive."""
    manifest = {"format": 1, "panel": panel, "flavour": "", "panel_version": "",
                "agent_version": "", "hostname": "", "created_at": db.now(), "notes": [], **extra}
    agent.build_archive(target, manifest, [("db/" + name, source)])


def keep_ids(backups, last, daily, weekly):
    """`backups` is newest first. Keeps the newest few, then the newest of each recent day and week."""
    keep = {item["id"] for item in backups[:max(1, last)]} | {item["id"] for item in backups if item["pinned"]}
    for limit, pattern in ((daily, "%Y-%m-%d"), (weekly, "%G-%V")):
        groups = {}
        for item in backups:
            groups.setdefault(datetime.fromtimestamp(item["created_at"], TEHRAN).strftime(pattern), item["id"])
        keep.update(list(groups.values())[:limit])
    return keep


def prune(server_id, panel):
    server = db.one("SELECT keep_last, keep_daily, keep_weekly FROM servers WHERE id = ?", server_id)
    limits = [server[key] if server[key] is not None else db.setting(key)
              for key in ("keep_last", "keep_daily", "keep_weekly")]
    backups = db.rows("SELECT id, path, pinned, created_at FROM backups WHERE server_id = ? AND panel = ? "
                      "ORDER BY created_at DESC, id DESC", server_id, panel)
    keep = keep_ids(backups, *limits)
    # A file that is half sent must stay until its last part has arrived.
    keep.update(row["backup_id"] for row in db.rows(
        "SELECT backup_id FROM deliveries WHERE server_id = ? AND panel = ? AND status = 'pending'", server_id, panel))
    for item in backups:
        if item["id"] not in keep:
            delete(item)


def prune_all():
    for pair in db.rows("SELECT DISTINCT server_id, panel FROM backups"):
        prune(pair["server_id"], pair["panel"])


def delete(backup):
    db.execute("DELETE FROM backups WHERE id = ?", backup["id"])
    backup_path(backup).unlink(missing_ok=True)


def extract_database(backup, target):
    """The first database in the archive, for an operator who wants only x-ui.db. Returns its name."""
    with tarfile.open(backup_path(backup), "r:gz") as tar:
        for member in tar:
            if member.name.startswith("db/") and member.isreg():
                with tar.extractfile(member) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                return os.path.basename(member.name)
    return None


def usage():
    disk = shutil.disk_usage(db.DATA)
    return {"backups": db.value("SELECT COALESCE(SUM(size), 0) FROM backups"), "free": disk.free, "total": disk.total}


HISTORY_DAYS = 14
_history = {"key": None, "servers": {}}


def history():
    """{server id: {day number in Tehran: [good runs, failed runs]}}, counted again only after a run has ended."""
    today = (db.now() + 12600) // 86400
    runs = db.one("SELECT MAX(id) AS last, (SELECT COUNT(*) FROM runs WHERE status = 'running') AS open FROM runs")
    key = (str(db.DATA), today, runs["last"], runs["open"], db.value("SELECT COUNT(*) FROM servers"))
    if _history["key"] != key:
        servers = defaultdict(dict)
        for row in db.rows("SELECT server_id, (started_at + 12600) / 86400 AS day, "
                           "SUM(status IN ('failed', 'partial')) AS failed, COUNT(*) AS total FROM runs "
                           "WHERE started_at >= ? AND status != 'running' GROUP BY server_id, day",
                           (today - HISTORY_DAYS + 1) * 86400 - 12600):
            servers[row["server_id"]][row["day"]] = [row["total"] - row["failed"], row["failed"]]
        _history.update(key=key, servers=servers, today=today)
    return _history["servers"], today


def days_of(server_id):
    """ok, mixed, failed or none for each of the last days, oldest first."""
    servers, today = history()
    found = servers.get(server_id, {})
    result = []
    for day in range(today - HISTORY_DAYS + 1, today + 1):
        good, failed = found.get(day, (0, 0))
        result.append("mixed" if good and failed else "ok" if good else "failed" if failed else "none")
    return result


def series():
    """Good and failed runs of all servers for each day in Tehran, oldest first."""
    servers, today = history()
    result = []
    for day in range(today - HISTORY_DAYS + 1, today + 1):
        pairs = [found[day] for found in servers.values() if day in found]
        result.append({"day": datetime.fromtimestamp(day * 86400, timezone.utc).strftime("%Y-%m-%d"),
                       "ok": sum(pair[0] for pair in pairs), "failed": sum(pair[1] for pair in pairs)})
    return result
