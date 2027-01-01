"""python -m hub init | serve | password | migrate"""
import argparse
import asyncio
import getpass
import json
import logging
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from . import config, db, security, storage


def read_password():
    given = os.environ.pop("HUB_ADMIN_PASSWORD", "")
    password = given or getpass.getpass("Password (10 characters or more): ")
    if not given and password != getpass.getpass("Again: "):
        sys.exit("The two passwords are not the same.")
    if len(password) < 10:
        sys.exit("The password must have 10 characters or more.")
    return password


def set_admin(username, password):
    db.execute("INSERT INTO users (username, password) VALUES (?, ?) "
               "ON CONFLICT(username) DO UPDATE SET password = excluded.password",
               username, security.hash_password(password))
    db.execute("DELETE FROM sessions")


def migrate(folder):
    """Takes the servers, the upload token and the .db files of the old version. The old folder is only read."""
    source = Path(folder) / "data"
    old = json.loads((source / "config.json").read_text(encoding="utf-8"))
    if old.get("upload_token"):
        db.set_setting("legacy_token_hash", security.token_hash(old["upload_token"]))
        db.set_setting("legacy_enabled", True)
    names = {item["ip"]: item.get("name") or item["ip"] for item in old.get("servers", []) if item.get("ip")}
    files = []
    for path in (source / "backups").glob("backup__*.db"):
        match = re.fullmatch(r"backup__(.+)__(\d{8}_\d{6})\.db", path.name)
        if match:
            address = match.group(1).replace("_", ".")
            names.setdefault(address, address)
            at = datetime.strptime(match.group(2), "%Y%m%d_%H%M%S").replace(tzinfo=storage.TEHRAN)
            files.append((int(at.timestamp()), address, path))
    ids = {}
    for address, name in names.items():
        known = db.value("SELECT id FROM servers WHERE address = ?", address)
        ids[address] = known or db.insert("servers", name=name, mode="legacy", panel="xui", address=address,
                                          interval_minutes=db.setting("interval_minutes"), created_at=db.now())
    moved, bad = 0, []
    for at, address, path in sorted(files):
        if db.one("SELECT 1 FROM backups WHERE server_id = ? AND created_at = ?", ids[address], at):
            continue
        with storage.workdir() as work:
            archive = os.path.join(work, "old.tar.gz")
            storage.wrap_database("xui", "x-ui.db", str(path), archive, engine="sqlite", created_at=at)
            try:
                ident, new = storage.save(ids[address], None, archive)
            except storage.BadArchive as error:
                bad.append(f"{path.name}: {error}")
                continue
        if new:
            db.update("backups", ident, created_at=at)
            moved += 1
    print(f"{len(names)} servers, {moved} backups taken over.")
    for line in bad:
        print(f"  not taken, damaged: {line}")


async def serve():
    import uvicorn
    from .app import app, legacy_app
    settings = config.load()
    options = {"host": settings["host"], "log_level": "warning", "server_header": False, "timeout_keep_alive": 30}
    main = {**options, "port": settings["port"], "proxy_headers": settings["host"] == "127.0.0.1"}
    if settings["tls"] != "none":
        main["ssl_certfile"], main["ssl_keyfile"] = config.certificate()
    servers = [uvicorn.Server(uvicorn.Config(app, **main))]
    if settings["legacy_port"]:
        servers.append(uvicorn.Server(uvicorn.Config(legacy_app, **options, port=settings["legacy_port"])))
    logging.getLogger("hub").info("listening on %s:%s (tls: %s)", settings["host"], settings["port"], settings["tls"])
    await asyncio.gather(*(server.serve() for server in servers))


def main():
    parser = argparse.ArgumentParser(prog="hub")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("serve")
    init = commands.add_parser("init")
    init.add_argument("--username", default="admin")
    init.add_argument("--host", default="0.0.0.0")
    init.add_argument("--port", type=int, default=8443)
    init.add_argument("--tls", choices=["self", "files", "none"], default="self")
    init.add_argument("--cert", default="")
    init.add_argument("--key", default="")
    init.add_argument("--legacy-port", type=int, default=0)
    password = commands.add_parser("password")
    password.add_argument("--username", default="admin")
    old = commands.add_parser("migrate")
    old.add_argument("--from", dest="folder", default="/root/backup-hub")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # its lines hold the bot's token
    logging.getLogger("paramiko").setLevel(logging.CRITICAL)
    if hasattr(os, "umask"):
        os.umask(0o077)
    db.init()
    if args.command == "serve":
        asyncio.run(serve())
    elif args.command == "init":
        config.save(host=args.host, port=args.port, tls=args.tls, cert=args.cert, key=args.key,
                    legacy_port=args.legacy_port)
        if args.tls != "none":
            config.certificate()
        set_admin(args.username, read_password())
    elif args.command == "password":
        set_admin(args.username, read_password())
    else:
        migrate(args.folder)


if __name__ == "__main__":
    main()
