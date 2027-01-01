#!/usr/bin/env python3
"""Backup Hub agent: finds the VPN panels on a server and makes consistent backups.

One file, standard library only, Python 3.7+. It is used in three ways:

  agent.py run                      service loop on a panel server (talks to the hub)
  agent.py collect --panel X --out  one backup to a directory (the hub runs this over SSH)
  agent.py detect                   list the panels found, as JSON

The hub imports PANELS from here too, so there is one list of supported panels.
"""
import argparse
import base64
import glob
import hashlib
import hmac
import http.client
import io
import json
import os
import re
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.parse import unquote, urlparse

AGENT_VERSION = "4.0.0"
CONFIG_PATH = "/etc/backup-hub-agent.json"
MAX_EXTRA_FILE = 64 * 1024 * 1024  # a single non-database file larger than this is skipped, and said so

# Each panel says where it lives and how its database is found. Nothing here writes to the panel.
#   marks    any of these paths existing means the panel is installed
#   db       sqlite: list of paths | env: read a database URL from an env file | pg-container | pg-host
#   files    what a restore needs besides the database
#   service  systemd units and containers, for the version
PANELS = {
    "xui": {
        "title": "3x-ui / x-ui",
        "marks": ["/etc/x-ui/x-ui.db", "/usr/local/x-ui/x-ui", "/etc/3x-ui/x-ui.db", "/opt/3x-ui/x-ui.db",
                  "/opt/x-ui/x-ui.db", "/usr/local/x-ui/x-ui.db", "/usr/local/3x-ui/x-ui.db"],
        "db": {"type": "xui"},
        "files": ["/usr/local/x-ui/bin/config.json", "/etc/default/x-ui", "/etc/sysconfig/x-ui", "/etc/conf.d/x-ui",
                  "/etc/x-ui/x-ui.env", "/etc/systemd/system/x-ui.service.d", "/root/cert"],
        "version_cmd": ["/usr/local/x-ui/x-ui", "-v"],
        "image": "3x-ui",
    },
    "pasarguard": {
        "title": "PasarGuard",
        "marks": ["/opt/pasarguard/docker-compose.yml", "/opt/pasarguard/.env"],
        "db": {"type": "env", "env": "/opt/pasarguard/.env", "key": "SQLALCHEMY_DATABASE_URL",
               "default": "sqlite:////var/lib/pasarguard/db.sqlite3", "project": "/opt/pasarguard"},
        "files": ["/opt/pasarguard/.env", "/opt/pasarguard/docker-compose.yml", "/var/lib/pasarguard",
                  "/var/lib/pg-node/certs"],
        "image": "pasarguard/panel",
    },
    "marzban": {
        "title": "Marzban",
        "marks": ["/opt/marzban/docker-compose.yml", "/opt/marzban/.env"],
        "db": {"type": "env", "env": "/opt/marzban/.env", "key": "SQLALCHEMY_DATABASE_URL",
               "default": "sqlite:////var/lib/marzban/db.sqlite3", "project": "/opt/marzban"},
        "files": ["/opt/marzban/.env", "/opt/marzban/docker-compose.yml", "/var/lib/marzban",
                  "/var/lib/marzban-node"],
        "image": "marzban",
    },
    "marzneshin": {
        "title": "Marzneshin",
        "marks": ["/etc/opt/marzneshin/docker-compose.yml", "/etc/opt/marzneshin/.env"],
        "db": {"type": "env", "env": "/etc/opt/marzneshin/.env", "key": "SQLALCHEMY_DATABASE_URL",
               "default": "sqlite:////var/lib/marzneshin/db.sqlite3", "project": "/etc/opt/marzneshin"},
        "files": ["/etc/opt/marzneshin", "/var/lib/marzneshin", "/var/lib/marznode"],
        "image": "marzneshin",
    },
    "rebecca": {
        "title": "Rebecca",
        "marks": ["/opt/rebecca/.env", "/opt/rebecca/docker-compose.yml"],
        "db": {"type": "env", "env": "/opt/rebecca/.env", "key": "SQLALCHEMY_DATABASE_URL",
               "default": "sqlite:////var/lib/rebecca/db.sqlite3", "project": "/opt/rebecca"},
        "files": ["/opt/rebecca/.env", "/opt/rebecca/docker-compose.yml", "/opt/rebecca/.install-mode",
                  "/var/lib/rebecca"],
        "image": "rebecca",
    },
    "remnawave": {
        "title": "Remnawave",
        "marks": ["/opt/remnawave/docker-compose.yml"],
        "db": {"type": "env", "env": "/opt/remnawave/.env", "key": "DATABASE_URL", "default": "",
               "project": "/opt/remnawave"},
        "files": ["/opt/remnawave"],
        "image": "remnawave/backend",
    },
    "hiddify": {
        "title": "Hiddify Manager",
        "marks": ["/opt/hiddify-manager"],
        "db": {"type": "hiddify"},
        "files": ["/opt/hiddify-manager/data"],
        "skip": ["/opt/hiddify-manager/data/log", "/opt/hiddify-manager/data/mysql",
                 "/opt/hiddify-manager/data/redis", "/opt/hiddify-manager/data/backup"],
    },
    "sui": {
        "title": "S-UI",
        "marks": ["/usr/local/s-ui/db/s-ui.db"],
        "db": {"type": "sqlite", "paths": ["/usr/local/s-ui/db/s-ui.db"]},
        "files": ["/etc/systemd/system/s-ui.service.d", "/root/cert"],
        "version_cmd": ["/usr/local/s-ui/sui", "-v"],
    },
    "xboard": {
        "title": "Xboard",
        "marks": ["/opt/Xboard/.env"],
        "db": {"type": "laravel", "env": "/opt/Xboard/.env", "project": "/opt/Xboard",
               "sqlite_root": "/opt/Xboard/.docker/.data"},
        "files": ["/opt/Xboard/.env", "/opt/Xboard/compose.yaml", "/opt/Xboard/docker-compose.yml",
                  "/opt/Xboard/plugins", "/opt/Xboard/storage/theme"],
        "image": "xboard",
    },
    "ibsng": {
        "title": "IBSng",
        "marks": ["/usr/local/IBSng", "/opt/ibsng"],
        "db": {"type": "pg-host", "name": "IBSng"},
        "files": ["/usr/local/IBSng/db.conf", "/usr/local/IBSng/core/db_conf.py", "/opt/ibsng/.env",
                  "/opt/ibsng/docker-compose.yml"],
    },
    "blitz": {
        "title": "Blitz (Hysteria2)",
        "marks": ["/etc/hysteria/config.json", "/etc/hysteria/users.json"],
        "db": None,
        "files": ["/etc/hysteria"],
        "skip": ["/etc/hysteria/hysteria2_venv"],
    },
    "wgdashboard": {
        "title": "WGDashboard",
        "marks": ["/opt/WGDashboard/src/wg-dashboard.ini"],
        "db": {"type": "sqlite", "paths": ["/opt/WGDashboard/src/db/*.db"]},
        "files": ["/etc/wireguard", "/etc/amnezia/amneziawg", "/opt/WGDashboard/src/wg-dashboard.ini"],
    },
    "wgeasy": {
        "title": "wg-easy",
        "marks": ["/etc/docker/containers/wg-easy"],
        "db": {"type": "container-copy", "image": "wg-easy", "path": "/etc/wireguard"},
        "files": ["/etc/docker/containers/wg-easy"],
        "image": "wg-easy",
    },
    "amneziawg": {
        "title": "AmneziaWG",
        "marks": ["/etc/amnezia/amneziawg"],
        "db": None,
        "files": ["/etc/amnezia/amneziawg"],
    },
    "outline": {
        "title": "Outline",
        "marks": ["/opt/outline/persisted-state"],
        "db": None,
        "files": ["/opt/outline"],
        "image": "shadowbox",
    },
    "openvpn": {
        "title": "OpenVPN",
        "marks": ["/etc/openvpn/server", "/etc/openvpn/server.conf"],
        "db": None,
        "files": ["/etc/openvpn", "/root/openvpn-install.sh"],
    },
    "openvpnas": {
        "title": "OpenVPN Access Server",
        "marks": ["/usr/local/openvpn_as/etc/db"],
        "db": {"type": "sqlite", "paths": ["/usr/local/openvpn_as/etc/db/*.db"]},
        "files": ["/usr/local/openvpn_as/etc/as.conf"],
    },
    "softether": {
        "title": "SoftEther",
        "marks": ["/usr/local/vpnserver/vpn_server.config", "/opt/vpnserver/vpn_server.config",
                  "/opt/softether/vpn_server.config"],
        "db": None,
        "files": ["/usr/local/vpnserver/vpn_server.config", "/opt/vpnserver/vpn_server.config",
                  "/opt/softether/vpn_server.config"],
    },
    "custom": {
        "title": "Custom paths",
        "marks": [],
        "db": None,
        "files": [],
    },
}

SQLITE_MAGIC = b"SQLite format 3\x00"


class BackupError(Exception):
    """A backup that must not be reported as good. The text is shown to the operator."""


def root_path(path):
    """Tests point AGENT_ROOT at a folder that looks like a server; on a server it is empty."""
    return os.environ.get("AGENT_ROOT", "") + path


def run(cmd, env=None, stdout=None, timeout=1800):
    full_env = dict(os.environ)
    full_env.update(env or {})
    try:
        done = subprocess.run(cmd, env=full_env, stdin=subprocess.DEVNULL, timeout=timeout,
                              stdout=stdout if stdout is not None else subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        raise BackupError("command not found: %s" % cmd[0])
    except subprocess.TimeoutExpired:
        raise BackupError("%s took longer than %d seconds" % (cmd[0], timeout))
    return done


def output(cmd, timeout=20):
    try:
        done = run(cmd, timeout=timeout)
    except (BackupError, OSError):
        return ""
    return done.stdout.decode("utf-8", "replace").strip() if done.returncode == 0 else ""


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_env(path):
    values = {}
    try:
        with open(root_path(path), encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if line.startswith("export "):
                    line = line[7:]
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                value = value.strip()
                if value[:1] in "\"'" and value[:1]:
                    end = value.find(value[0], 1)
                    value = value[1:end] if end > 0 else value[1:]
                else:
                    value = re.split(r"\s+#", value)[0].strip()
                values[key.strip()] = value
    except OSError:
        pass
    return values


# ---------------------------------------------------------------- detection

def image_version(needle):
    """The tag, or the version label when the tag is only `latest`."""
    for line in output(["docker", "ps", "-a", "--format", "{{.ID}} {{.Image}}"]).splitlines():
        ident, _, image = line.partition(" ")
        repository, _, tag = image.partition("@")[0].rpartition(":") if ":" in image.rsplit("/", 1)[-1] \
            else (image, "", "")
        if not repository.lower().endswith(needle):  # marzban, not marzban-node
            continue
        if re.search(r"\d", tag) and "latest" not in tag:
            return tag
        label = output(["docker", "inspect", "--format",
                        '{{index .Config.Labels "org.opencontainers.image.version"}}', ident])
        return label if re.search(r"\d", label) else ""
    return ""


def panel_version(panel):
    spec = PANELS[panel]
    text = ""
    command = spec.get("version_cmd")
    if command and os.path.exists(root_path(command[0])):
        text = output([root_path(command[0])] + command[1:])
    if not text and spec.get("image"):
        text = image_version(spec["image"])
    found = re.search(r"\d+\.\d+(?:\.\d+)?(?:[-.\w]*)?", text)
    return found.group(0) if found else ""


def xui_docker_db():
    """3x-ui in Docker keeps its database wherever the operator mounted /etc/x-ui."""
    for line in output(["docker", "ps", "-a", "--format", "{{.ID}} {{.Image}}"]).splitlines():
        ident, _, image = line.partition(" ")
        if re.search(r"x-ui(:|@|$)", image):
            folder = output(["docker", "inspect", "--format",
                             '{{range .Mounts}}{{if eq .Destination "/etc/x-ui"}}{{.Source}}{{end}}{{end}}', ident])
            if folder and os.path.isfile(folder + "/x-ui.db"):
                return folder + "/x-ui.db"
    return ""


def xui_flavour():
    """3x-ui, alireza0/x-ui, TX-UI and the old x-ui share every path; the menu script names its own repository."""
    try:
        with open(root_path("/usr/bin/x-ui"), encoding="utf-8", errors="replace") as handle:
            text = handle.read(400000).lower()
    except OSError:
        return "3x-ui" if image_version("3x-ui") else ""
    for needle, name in (("mhsanaei/3x-ui", "3x-ui"), ("alireza0/x-ui", "alireza-x-ui"), ("tx-ui", "tx-ui"),
                         ("xeefei/", "x-panel"), ("vaxilu/x-ui", "x-ui"), ("franzkafkayu/x-ui", "x-ui")):
        if needle in text:
            return name
    return ""


def detect():
    found = []
    for panel, spec in PANELS.items():
        if any(os.path.exists(root_path(mark)) for mark in spec["marks"]) or (panel == "xui" and xui_docker_db()):
            item = {"panel": panel, "version": panel_version(panel)}
            if panel == "xui":
                item["flavour"] = xui_flavour()
            found.append(item)
    return found


# ---------------------------------------------------------------- databases

def dump_sqlite(source, target):
    """SQLite's own online backup. A plain copy of a live file misses the write-ahead log."""
    if not os.path.exists(source):
        raise BackupError("database not found: %s" % source)
    try:
        # Read-only, so a wrong path can never create an empty database on the panel.
        uri = "file:%s?mode=ro" % source.replace("\\", "/").replace("?", "%3f").replace("#", "%23")
        src = sqlite3.connect(uri, uri=True, timeout=60)
        dst = sqlite3.connect(target)
        try:
            src.backup(dst)
            dst.commit()
            result = dst.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            dst.close()
            src.close()
    except sqlite3.Error as error:
        raise BackupError("sqlite backup of %s failed: %s" % (source, error))
    if result != "ok":
        raise BackupError("database is damaged (%s): %s" % (source, result))


def parse_db_url(url):
    parts = urlparse(url)
    scheme = parts.scheme.split("+")[0].lower()
    engine = {"postgres": "postgresql", "postgresql": "postgresql", "mysql": "mysql", "mariadb": "mysql",
              "sqlite": "sqlite"}.get(scheme)
    if not engine:
        raise BackupError("unknown database in the panel's settings: %s" % (scheme or "empty"))
    if engine == "sqlite":
        path = url.split("://", 1)[1].split("?", 1)[0]
        return {"engine": engine, "path": path[1:] if path.startswith("//") else path}
    return {"engine": engine, "user": unquote(parts.username or ""), "password": unquote(parts.password or ""),
            "host": parts.hostname or "127.0.0.1", "port": parts.port, "name": parts.path.lstrip("/")}


DB_IMAGES = {"mysql": ("mariadb", "mysql", "percona"), "postgresql": ("timescale", "postgres")}
NOT_DB = ("phpmyadmin", "pgbouncer", "pgadmin", "exporter", "backup")


def find_db_container(engine, project, host=""):
    """The running database container of this compose project."""
    lines = output(["docker", "ps", "--format",
                    '{{.ID}}\t{{.Image}}\t{{.Names}}\t{{.Label "com.docker.compose.project.working_dir"}}'
                    '\t{{.Label "com.docker.compose.service"}}']).splitlines()
    matches = []
    for line in lines:
        cells = (line.split("\t") + [""] * 5)[:5]
        ident, image, name, folder, service = cells
        low = image.lower()
        if any(word in low for word in NOT_DB) or not any(word in low for word in DB_IMAGES[engine]):
            continue
        score = 0
        if project and os.path.normpath(folder or "-") == os.path.normpath(project):
            score += 2
        if host and host in (service, name):
            score += 1
        matches.append((score, ident))
    matches.sort(reverse=True)
    if not matches:
        return ""
    # Another project's database must never be saved under this panel's name.
    if matches[0][0] == 0 and len(matches) > 1:
        raise BackupError("several database containers are running and none belongs to %s" % project)
    return matches[0][1]


def check_mysql_dump(path):
    with open(path, "rb") as handle:
        handle.seek(0, 2)
        handle.seek(max(0, handle.tell() - 400))
        tail = handle.read()
    if b"Dump completed" not in tail:
        raise BackupError("the MySQL dump is not complete")


def check_pg_dump(path):
    with open(path, "rb") as handle:
        if handle.read(5) != b"PGDMP":
            raise BackupError("the PostgreSQL dump is not valid")


def last_line(raw):
    lines = [line for line in raw.decode("utf-8", "replace").splitlines() if line.strip()
             and "Using a password" not in line]
    return lines[-1][:300] if lines else "no message"


def dump_mysql(db, target, project):
    container = find_db_container("mysql", project, db["host"])
    flags = "--single-transaction --quick --routines --triggers --no-tablespaces"
    # Passwords go through the environment: an argument is visible to every user in `ps`.
    pick = 'D=$(command -v mariadb-dump || command -v mysqldump) || exit 127; '
    attempts = []
    if container:
        attempts.append((["docker", "exec", container, "sh", "-c",
                          'export MYSQL_PWD="${MARIADB_ROOT_PASSWORD:-$MYSQL_ROOT_PASSWORD}"; ' + pick
                          + 'exec "$D" -uroot ' + flags + ' "$0"', db["name"]], {}))
        attempts.append((["docker", "exec", "-e", "MYSQL_PWD", container, "sh", "-c",
                          pick + 'exec "$D" -u"$1" ' + flags + ' "$0"', db["name"], db["user"]],
                         {"MYSQL_PWD": db["password"]}))
    else:
        attempts.append((["sh", "-c", pick + 'exec "$D" -h"$1" -P"$2" -u"$3" ' + flags + ' "$0"', db["name"],
                          db["host"], str(db["port"] or 3306), db["user"]], {"MYSQL_PWD": db["password"]}))
    dump_with(attempts, target, check_mysql_dump, "MySQL")


def dump_postgres(db, target, project):
    container = find_db_container("postgresql", project, db["host"])
    attempts = []
    if container:
        attempts.append((["docker", "exec", container, "sh", "-c",
                          'export PGPASSWORD="$POSTGRES_PASSWORD"; exec pg_dump -Fc -U "${POSTGRES_USER:-postgres}" -d "$0"',
                          db["name"]], {}))
        attempts.append((["docker", "exec", "-e", "PGPASSWORD", container, "pg_dump", "-Fc", "-U", db["user"],
                          "-d", db["name"]], {"PGPASSWORD": db["password"]}))
    else:
        attempts.append((["pg_dump", "-Fc", "-h", db["host"], "-p", str(db["port"] or 5432), "-U", db["user"],
                          "-d", db["name"]], {"PGPASSWORD": db["password"]}))
    dump_with(attempts, target, check_pg_dump, "PostgreSQL")


def dump_with(attempts, target, check, label):
    message = ""
    for command, env in attempts:
        with open(target, "wb") as handle:
            done = run(command, env=env, stdout=handle)
        if done.returncode == 0:
            check(target)
            return
        message = last_line(done.stderr)
    raise BackupError("%s dump failed: %s" % (label, message))


def parse_pg_dsn(dsn):
    """XUI_DB_DSN is either a URL or libpq's `host=... user=...`."""
    if "://" in dsn:
        return parse_db_url(dsn)
    pairs = dict(re.findall(r"(\w+)\s*=\s*'?((?<=')[^']*|[^\s']+)", dsn))
    return {"engine": "postgresql", "user": pairs.get("user", "postgres"), "password": pairs.get("password", ""),
            "host": pairs.get("host", "127.0.0.1"), "port": pairs.get("port"), "name": pairs.get("dbname", "x-ui")}


def dump_database(panel, folder):
    """Writes the database into `folder`. Returns (engine, [file names], [paths the file archive must leave out])."""
    spec = PANELS[panel]["db"]
    if not spec:
        return "files", [], []
    kind = spec["type"]

    if kind == "xui":
        env = {}
        for path in ("/etc/default/x-ui", "/etc/sysconfig/x-ui", "/etc/conf.d/x-ui"):
            env.update(read_env(path))
        if env.get("XUI_DB_TYPE", "").lower().startswith("postgres"):
            dump_postgres(parse_pg_dsn(env.get("XUI_DB_DSN", "")), os.path.join(folder, "x-ui.dump"), "")
            return "postgresql", ["x-ui.dump"], []
        paths = []
        if env.get("XUI_DB_FOLDER"):
            paths.append(env["XUI_DB_FOLDER"].rstrip("/") + "/x-ui.db")
        paths += [mark for mark in PANELS[panel]["marks"] if mark.endswith(".db")]
        for path in paths:
            if os.path.isfile(root_path(path)):
                dump_sqlite(root_path(path), os.path.join(folder, "x-ui.db"))
                return "sqlite", ["x-ui.db"], []
        mounted = xui_docker_db()
        if mounted:
            dump_sqlite(mounted, os.path.join(folder, "x-ui.db"))
            return "sqlite", ["x-ui.db"], []
        raise BackupError("x-ui.db was not found")

    if kind == "sqlite":
        names = []
        for pattern in spec["paths"]:
            for path in sorted(glob.glob(root_path(pattern))):
                name = os.path.basename(path)
                dump_sqlite(path, os.path.join(folder, name))
                names.append(name)
        if not names:
            raise BackupError("no database found in %s" % ", ".join(spec["paths"]))
        return "sqlite", names, []

    if kind in ("env", "laravel"):
        env = read_env(spec["env"])
        if kind == "env":
            url = env.get(spec["key"]) or spec["default"]
            # Compose files of some panels build the URL from parts: postgresql://${USER}:${PASSWORD}@...
            url = re.sub(r"\$\{(\w+)(?::-[^}]*)?\}", lambda m: env.get(m.group(1), ""), url)
            if not url:
                raise BackupError("%s is empty in %s" % (spec["key"], spec["env"]))
            db = parse_db_url(url)
        elif env.get("DB_CONNECTION", "sqlite") == "sqlite":
            found = sorted(glob.glob(root_path(spec["sqlite_root"] + "/*.sqlite")))
            if not found:
                raise BackupError("no SQLite file in %s" % spec["sqlite_root"])
            dump_sqlite(found[0], os.path.join(folder, "database.sqlite"))
            return "sqlite", ["database.sqlite"], []
        else:
            db = {"engine": "postgresql" if env["DB_CONNECTION"] == "pgsql" else "mysql",
                  "user": env.get("DB_USERNAME", ""), "password": env.get("DB_PASSWORD", ""),
                  "host": env.get("DB_HOST", "127.0.0.1"), "port": env.get("DB_PORT"),
                  "name": env.get("DB_DATABASE", "")}
        if db["engine"] == "sqlite":
            dump_sqlite(root_path(db["path"]), os.path.join(folder, "db.sqlite3"))
            return "sqlite", ["db.sqlite3"], [db["path"] + tail for tail in ("", "-wal", "-shm", "-journal")]
        if db["engine"] == "mysql":
            dump_mysql(db, os.path.join(folder, "db.sql"), spec["project"])
            return "mysql", ["db.sql"], []
        dump_postgres(db, os.path.join(folder, "db.dump"), spec["project"])
        return "postgresql", ["db.dump"], []

    if kind == "hiddify":
        base = root_path("/opt/hiddify-manager")
        script = next((p for p in (base + "/services/panel/backup.sh", base + "/hiddify-panel/backup.sh")
                       if os.path.exists(p)), "")
        if not script:
            raise BackupError("the backup script of Hiddify was not found")
        started = time.time() - 2
        done = run(["bash", script], timeout=600)
        made = [p for pattern in ("/data/backup/*.json", "/hiddify-panel/backup/*.json")
                for p in glob.glob(base + pattern) if os.path.getmtime(p) >= started]
        if done.returncode != 0 or not made:
            raise BackupError("the backup of Hiddify failed: %s" % last_line(done.stderr))
        shutil.copyfile(max(made, key=os.path.getmtime), os.path.join(folder, "hiddify.json"))
        return "json", ["hiddify.json"], []

    if kind == "pg-host":
        target = os.path.join(folder, "db.dump")
        # runuser, because sudo is missing on many small images
        dump_with([(["runuser", "-u", "postgres", "--", "pg_dump", "-Fc", spec["name"]], {})], target,
                  check_pg_dump, "PostgreSQL")
        return "postgresql", ["db.dump"], []

    if kind == "container-copy":
        for line in output(["docker", "ps", "--format", "{{.ID}} {{.Image}}"]).splitlines():
            ident, _, image = line.partition(" ")
            if spec["image"] in image:
                target = os.path.join(folder, "data.tar")
                with open(target, "wb") as handle:
                    done = run(["docker", "cp", "%s:%s" % (ident, spec["path"]), "-"], stdout=handle)
                if done.returncode != 0:
                    raise BackupError("docker cp failed: %s" % last_line(done.stderr))
                return "files", ["data.tar"], []
        raise BackupError("no running %s container" % spec["image"])

    raise BackupError("unknown database type %s" % kind)


# ---------------------------------------------------------------- archive

# Live database folders are useless as plain copies, and the dump already holds their content.
SKIP_NAMES = {"mysql", "mariadb", "postgres", "postgresql", "pgdata", "redis", "valkey", "timescaledb", "node_modules",
              "__pycache__", "backup", "backups", "logs", "log", "xray-core", "cache"}
SKIP_SUFFIXES = (".log", ".sock", ".pid", "-wal", "-shm", ".dat", ".mmdb", ".tmp")


def walk_files(paths, skip):
    skip = {os.path.normpath(item) for item in skip}
    for path in paths:
        full = root_path(path)
        if os.path.isfile(full):
            if os.path.normpath(path) not in skip:
                yield path, full
            continue
        for base, folders, names in os.walk(full):
            inner = path + base[len(full):].replace("\\", "/")
            folders[:] = sorted(f for f in folders
                                if f.lower() not in SKIP_NAMES and os.path.normpath(inner + "/" + f) not in skip)
            for name in sorted(names):
                item = inner + "/" + name
                if name.lower().endswith(SKIP_SUFFIXES) or os.path.normpath(item) in skip:
                    continue
                if os.path.isfile(os.path.join(base, name)):
                    yield item, os.path.join(base, name)


def build_archive(target, manifest, members):
    """members: [(name in the archive, path on disk)]. The manifest goes first and lists every checksum."""
    content = hashlib.sha256()
    manifest["files"] = []
    for name, path in members:
        digest = sha256_file(path)
        manifest["files"].append({"name": name, "size": os.path.getsize(path), "sha256": digest})
        content.update(("%s %s\n" % (name, digest)).encode("utf-8"))
    manifest["content_hash"] = content.hexdigest()
    with tarfile.open(target, "w:gz", compresslevel=6) as tar:
        raw = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        info = tarfile.TarInfo("manifest.json")
        info.size, info.mode, info.mtime = len(raw), 0o600, int(time.time())
        tar.addfile(info, io.BytesIO(raw))
        for name, path in members:
            tar.add(path, arcname=name, recursive=False)


def collect(panel, folder, version="", flavour="", custom_paths=()):
    """One verified backup of one panel. Returns (archive path, manifest)."""
    if panel not in PANELS:
        raise BackupError("unknown panel: %s" % panel)
    os.makedirs(folder, exist_ok=True)
    work = tempfile.mkdtemp(prefix="work-", dir=folder)
    try:
        engine, databases, skip = dump_database(panel, work)
        spec = PANELS[panel]
        skip = list(skip) + list(spec.get("skip", []))
        members = [("db/" + name, os.path.join(work, name)) for name in databases]
        notes = []
        # A copy, because a file may change between its checksum and the archive.
        stage = os.path.join(work, "files")
        for path, full in walk_files(list(custom_paths) if panel == "custom" else spec["files"], skip):
            try:
                with open(full, "rb") as handle:
                    head = handle.read(16)
                size = os.path.getsize(full)
                if size > MAX_EXTRA_FILE and head != SQLITE_MAGIC:
                    notes.append("skipped, larger than 64 MB: %s" % path)
                    continue
                copy = os.path.join(stage, path.lstrip("/"))
                os.makedirs(os.path.dirname(copy), exist_ok=True)
                if head == SQLITE_MAGIC:
                    dump_sqlite(full, copy)
                else:
                    shutil.copyfile(full, copy)
                members.append(("files/" + path.lstrip("/"), copy))
            except (OSError, BackupError) as error:
                notes.append("not saved: %s (%s)" % (path, error))
        if not members:
            raise BackupError("nothing to back up was found for %s" % spec["title"])
        manifest = {"format": 1, "panel": panel, "flavour": flavour, "panel_version": version, "engine": engine,
                    "agent_version": AGENT_VERSION, "hostname": socket.gethostname(),
                    "created_at": int(time.time()), "notes": notes}
        target = os.path.join(folder, "%s.tar.gz" % panel)
        build_archive(target, manifest, members)
        return target, manifest
    finally:
        shutil.rmtree(work, ignore_errors=True)


def backup_selected(panel, folder, custom_paths=()):
    """Yields (panel, archive, manifest, error); with `auto`, one for each panel on the server."""
    found = {item["panel"]: item for item in detect()}
    if panel != "auto":
        wanted = [panel]
    else:
        wanted = list(found)
        if not wanted:
            yield "auto", None, None, "no supported panel was found on this server"
    for name in wanted:
        info = found.get(name, {})
        try:
            archive, manifest = collect(name, folder, info.get("version", ""), info.get("flavour", ""), custom_paths)
            yield name, archive, manifest, ""
        except BackupError as error:
            yield name, None, None, str(error)
        except Exception as error:  # one panel must not stop the others
            yield name, None, None, "%s: %s" % (type(error).__name__, error)


# ---------------------------------------------------------------- hub connection

class HubClient:
    def __init__(self, config):
        self.base = urlparse(config["hub_url"])
        self.token = config.get("token", "")
        self.pin = config.get("cert_sha256", "").lower()

    def connect(self, timeout):
        host, port = self.base.hostname, self.base.port
        if self.base.scheme != "https":
            return http.client.HTTPConnection(host, port or 80, timeout=timeout)
        context = ssl.create_default_context()
        if self.pin:  # self-signed hub: the exact certificate is checked below instead of a CA
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        connection = http.client.HTTPSConnection(host, port or 443, timeout=timeout, context=context)
        connection.connect()
        if self.pin:
            seen = hashlib.sha256(connection.sock.getpeercert(binary_form=True)).hexdigest()
            if not hmac.compare_digest(seen, self.pin):
                connection.close()
                raise OSError("the hub's certificate changed; install the agent again from the panel")
        return connection

    def request(self, method, path, body=None, headers=None, timeout=40):
        connection = self.connect(timeout)
        try:
            head = {"Authorization": "Bearer " + self.token, "User-Agent": "backup-hub-agent/" + AGENT_VERSION}
            head.update(headers or {})
            connection.request(method, self.base.path.rstrip("/") + path, body=body, headers=head)
            response = connection.getresponse()
            raw = response.read()
        finally:
            connection.close()
        try:
            data = json.loads(raw.decode("utf-8"))
        except ValueError:
            data = {}
        if response.status >= 400:
            detail = data.get("detail") if isinstance(data, dict) else ""
            raise OSError("hub answered %d %s" % (response.status, detail or ""))
        return data

    def post_json(self, path, data):
        return self.request("POST", path, json.dumps(data).encode("utf-8"), {"Content-Type": "application/json"})

    def upload(self, archive, run_id):
        size = os.path.getsize(archive)
        digest = sha256_file(archive)
        for attempt in range(4):
            try:
                with open(archive, "rb") as handle:
                    return self.request("PUT", "/agent/v2/backup", handle, {
                        "Content-Type": "application/gzip", "Content-Length": str(size),
                        "X-Backup-Sha256": digest, "X-Run-Id": str(run_id)}, timeout=300)
            except OSError as error:
                if attempt == 3 or "answered 4" in str(error):
                    raise
                time.sleep(5 * 3 ** attempt)


def log(message):
    print(message, flush=True)


def handle_task(hub, task):
    folder = tempfile.mkdtemp(prefix="backup-hub-")
    os.chmod(folder, 0o700)
    try:
        for panel, archive, _, error in backup_selected(task.get("panel", "auto"), folder, task.get("paths", [])):
            if archive:
                try:
                    hub.upload(archive, task["run_id"])
                    log("backup of %s sent" % panel)
                except OSError as failure:
                    error = "upload failed: %s" % failure
                finally:
                    os.remove(archive)
            if error:
                log("backup of %s failed: %s" % (panel, error))
                hub.post_json("/agent/v2/failure", {"run_id": task["run_id"], "panel": panel, "error": error[:500]})
        hub.post_json("/agent/v2/done", {"run_id": task["run_id"]})
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def service():
    with open(CONFIG_PATH, encoding="utf-8") as handle:
        hub = HubClient(json.load(handle))
    log("agent %s, hub %s" % (AGENT_VERSION, hub.base.hostname))
    panels, checked, wait = [], 0, 15
    while True:
        try:
            if time.time() - checked > 600:
                panels, checked = detect(), time.time()
            answer = hub.post_json("/agent/v2/poll", {"agent_version": AGENT_VERSION, "panels": panels,
                                                      "hostname": socket.gethostname()})
            wait = max(5, min(300, int(answer.get("poll_seconds", 15))))
            if answer.get("task"):
                handle_task(hub, answer["task"])
        except Exception as error:  # the loop must outlive a hub restart or a bad network
            log("error: %s" % error)
            wait = min(300, wait * 2)
        time.sleep(wait)


def enroll(hub_url, code, pin):
    hub = HubClient({"hub_url": hub_url, "cert_sha256": pin})
    answer = hub.post_json("/agent/v2/enroll", {"code": code, "hostname": socket.gethostname(), "panels": detect(),
                                                "agent_version": AGENT_VERSION})
    descriptor = os.open(CONFIG_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump({"hub_url": hub_url, "token": answer["token"], "cert_sha256": pin}, handle)
    log("connected as: %s" % answer.get("name", ""))


def main():
    parser = argparse.ArgumentParser(description="Backup Hub agent")
    commands = parser.add_subparsers(dest="command")
    commands.required = True
    commands.add_parser("run")
    commands.add_parser("detect")
    one = commands.add_parser("collect")
    one.add_argument("--panel", default="auto")
    one.add_argument("--out", required=True)
    one.add_argument("--paths", default="", help="base64 of a JSON list, for the custom panel")
    join = commands.add_parser("enroll")
    join.add_argument("--hub", required=True)
    join.add_argument("--code", required=True)
    join.add_argument("--pin", default="")
    args = parser.parse_args()
    os.umask(0o077)

    if args.command == "run":
        service()
    elif args.command == "detect":
        print(json.dumps(detect(), ensure_ascii=False))
    elif args.command == "enroll":
        enroll(args.hub, args.code, args.pin)
    else:
        paths = json.loads(base64.b64decode(args.paths).decode("utf-8")) if args.paths else []
        results = [{"panel": p, "archive": a, "error": e} for p, a, _, e in backup_selected(args.panel, args.out, paths)]
        print(json.dumps({"results": results, "panels": detect()}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, BackupError) as failure:
        sys.exit("error: %s" % failure)
