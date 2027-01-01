"""HTTP: the web panel's API, the agents' API, and the two addresses clients of the old version still use."""
import gzip
import hashlib
import ipaddress
import json
import logging
import os
import re
import secrets as random
import threading
import time
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field, StringConstraints
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from . import agent, config, db, destinations, panels, security, sources, storage, words, worker

log = logging.getLogger("hub")
STATIC = Path(__file__).parent / "static"
SESSION_DAYS = 14
ENROLL_MINUTES = 60
MAX_JSON = 1 << 20
clock = worker.Worker()


@asynccontextmanager
async def lifespan(_):
    db.init()
    if os.environ.get("HUB_WORKER", "1") == "1":
        clock.start()
    yield
    clock.close()


app = FastAPI(title="Backup Hub", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
legacy_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


def problem(message, field=None, status=422):
    return HTTPException(status, {"message": words.say(message), "field": field})


@app.middleware("http")
async def headers(request: Request, call_next):
    # The cookie is SameSite=Strict; the header is a second lock that no cross-site form can pick.
    if (request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD")
            and request.headers.get("x-hub") != "1"):
        return JSONResponse({"detail": {"message": words.say("درخواست نامعتبر")}}, 403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; "
        f"script-src 'self' {script_hashes()}; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


class Gate:
    """Notes the language a request asks for, and refuses large bodies before they are read. Two addresses take files, and both show their token first."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            words.ask(Request(scope).headers.get("x-language"))
        if scope["type"] == "http" and scope["method"] not in ("GET", "HEAD") and scope["path"] != "/agent/v2/backup":
            sent, limit = Request(scope).headers, MAX_JSON
            if scope["path"] == "/upload":
                limit = await run_in_threadpool(db.setting, "max_upload_mb") << 20
                token = Request(scope).query_params.get("token", "")
                if not await run_in_threadpool(legacy_token, token):
                    await run_in_threadpool(codes.fail, client_ip(Request(scope)))
                    return await JSONResponse({"detail": "invalid token"}, 403)(scope, receive, send)
            length = sent.get("content-length", "")
            if "transfer-encoding" in sent or (length and (not length.isdigit() or int(length) > limit)):
                return await JSONResponse({"detail": {"message": words.say("حجم درخواست زیاد است.")}}, 413)(scope, receive, send)
        await self.app(scope, receive, send)


app.add_middleware(Gate)
legacy_app.add_middleware(Gate)
_hashes = {}


def script_hashes():
    """The page has one inline script, which sets the theme before the first paint."""
    page = STATIC / "index.html"
    stamp = page.stat().st_mtime if page.exists() else 0
    if stamp not in _hashes:
        import base64
        scripts = re.findall(rb"<script>(.*?)</script>", page.read_bytes() if stamp else b"", re.S)
        _hashes.clear()
        _hashes[stamp] = " ".join(f"'sha256-{base64.b64encode(hashlib.sha256(s).digest()).decode()}'" for s in scripts)
    return _hashes[stamp]


# ------------------------------------------------------------------ login

class Throttle:
    """At most `limit` failures in `window` seconds for one address."""

    def __init__(self, limit=6, window=600):
        self.limit, self.window, self.seen, self.lock = limit, window, {}, threading.Lock()

    def check(self, key):
        with self.lock:
            recent = [at for at in self.seen.get(key, []) if at > time.time() - self.window]
            self.seen[key] = recent
            if not recent:
                del self.seen[key]
            if len(recent) >= self.limit:
                raise problem("تلاش ناموفق زیاد بود؛ چند دقیقه دیگر دوباره امتحان کن.", status=429)

    def fail(self, key):
        with self.lock:
            self.seen.setdefault(key, []).append(time.time())


logins, codes = Throttle(), Throttle(limit=20)


def client_ip(request: Request):
    return request.client.host if request.client else "?"


def current_user(request: Request):
    sid = request.cookies.get("hub_session")
    user = sid and db.one("SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.id = ? AND s.expires_at > ?",
                          security.token_hash(sid), db.now())
    if not user:
        raise problem("دوباره وارد شو.", status=401)
    return user


User = Annotated[dict, Depends(current_user)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Long = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]


class Login(BaseModel):
    username: str = Field(max_length=80)
    password: str = Field(max_length=200)


@app.post("/api/login")
def login(body: Login, request: Request, response: Response):
    ip = client_ip(request)
    logins.check(ip)
    user = db.one("SELECT * FROM users WHERE username = ?", body.username.strip())
    if not security.check_password(body.password, user and user["password"]):
        logins.fail(ip)
        log.warning("failed login from %s", ip)
        raise problem("نام کاربری یا رمز درست نیست.")
    sid = security.new_token()
    db.execute("INSERT INTO sessions VALUES (?, ?, ?)", security.token_hash(sid), user["id"],
               db.now() + SESSION_DAYS * 86400)
    response.set_cookie("hub_session", sid, max_age=SESSION_DAYS * 86400, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https")
    if words.asked():
        db.set_setting("language", words.asked())
    return {"username": user["username"]}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    db.execute("DELETE FROM sessions WHERE id = ?", security.token_hash(request.cookies.get("hub_session", "")))
    response.delete_cookie("hub_session")
    return {}


@app.get("/api/me")
def me(user: User):
    return {"username": user["username"]}


class NewPassword(BaseModel):
    current: str = Field(max_length=200)
    password: str = Field(min_length=10, max_length=200)


@app.post("/api/password")
def change_password(body: NewPassword, user: User, request: Request):
    logins.check(client_ip(request))
    if not security.check_password(body.current, user["password"]):
        logins.fail(client_ip(request))
        raise problem("رمز فعلی درست نیست.", "current")
    db.update("users", user["id"], password=security.hash_password(body.password))
    db.execute("DELETE FROM sessions WHERE user_id = ? AND id != ?", user["id"],
               security.token_hash(request.cookies["hub_session"]))
    return {}


# ------------------------------------------------------------------ servers

class ServerSecrets(BaseModel):
    username: Long = ""
    password: str = Field("", max_length=500)
    private_key: str = Field("", max_length=20000)
    token: str = Field("", max_length=2000)
    two_factor: str = Field("", max_length=100)
    insecure: bool = False


class ServerIn(BaseModel):
    name: Text
    mode: Literal["agent", "ssh", "api"]
    panel: str = "auto"
    paths: list[Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^/[^\x00]{1,300}$")]] = Field([], max_length=30)
    address: Long = ""
    secrets: ServerSecrets | None = None
    interval_minutes: int = Field(ge=1, le=10080)


class ServerPatch(BaseModel):
    name: Text | None = None
    panel: str | None = None
    paths: list[Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^/[^\x00]{1,300}$")]] | None = None
    address: Long | None = None
    secrets: ServerSecrets | None = None
    enabled: bool | None = None
    interval_minutes: int | None = Field(None, ge=1, le=10080)
    keep_last: int | None = Field(None, ge=1, le=10000)
    keep_daily: int | None = Field(None, ge=0, le=3650)
    keep_weekly: int | None = Field(None, ge=0, le=520)
    destinations: list[int] | None = None
    forget_host_key: bool = False


def get_server(ident: int):
    server = db.one("SELECT * FROM servers WHERE id = ?", ident)
    if not server:
        raise problem("این سرور پیدا نشد.", status=404)
    return server


def check_source(mode, panel, paths, address, secrets):
    if panel != "auto" and panel not in agent.PANELS:
        raise problem("این پنل پشتیبانی نمی‌شود.", "panel")
    if panel == "custom" and not paths:
        raise problem("حداقل یک مسیر بنویس.", "paths")
    if mode in ("ssh", "api") and not address:
        raise problem("آدرس را بنویس.", "address")
    if mode == "api":
        if panel not in panels.API_PANELS:
            raise problem("روش API فقط برای خانواده x-ui و S-UI است.", "panel")
        if not (secrets.get("token") or (panel == "xui" and secrets.get("username") and secrets.get("password"))):
            raise problem("توکن API یا نام کاربری و رمز پنل لازم است.", "token")
    if mode == "ssh" and not (secrets.get("password") or secrets.get("private_key")):
        raise problem("رمز یا کلید خصوصی SSH لازم است.", "password")


def show_server(server, full=False):
    detected = json.loads(server["detected"])
    last = db.rows("SELECT b.* FROM backups b JOIN (SELECT MAX(id) AS id FROM backups WHERE server_id = ? GROUP BY panel) n "
                   "ON n.id = b.id", server["id"])
    about = [panels.describe(b["panel"], b["flavour"], b["panel_version"]) for b in last]
    known = {item["panel"] for item in about}
    about += [panels.describe(d["panel"], d.get("flavour", ""), d.get("version", "")) for d in detected
              if d["panel"] not in known and server["panel"] in ("auto", d["panel"])]
    if not about and server["panel"] != "auto":
        about = [panels.describe(server["panel"])]
    totals = db.one("SELECT COUNT(*) AS count, COALESCE(SUM(size), 0) AS size, MAX(created_at) AS newest "
                    "FROM backups WHERE server_id = ?", server["id"])
    result = {key: server[key] for key in (
        "id", "name", "mode", "panel", "address", "interval_minutes", "last_seen", "last_ok_at", "last_error",
        "next_run_at", "agent_version", "hostname", "created_at")}
    result["last_error"] = words.say(result["last_error"])
    result.update(
        enabled=bool(server["enabled"]), status=worker.status_of(server), panels=about,
        running=worker.running(server["id"]) is not None, days=storage.days_of(server["id"]), backups=totals["count"], size=totals["size"],
        last_backup_at=totals["newest"], connected=server["mode"] not in ("agent",) or bool(server["token_hash"]))
    if full:
        stored = security.unseal(server["secrets"])
        result.update(
            paths=json.loads(server["paths"]), host_key=server["host_key"],
            keep_last=server["keep_last"], keep_daily=server["keep_daily"], keep_weekly=server["keep_weekly"],
            destinations=json.loads(server["destinations"]) if server["destinations"] is not None else None,
            username=stored.get("username", ""), insecure=bool(stored.get("insecure")),
            secrets_set=[key for key in ("password", "private_key", "token", "two_factor") if stored.get(key)],
            restore=[{"panel": item["panel"], "title": item["title"], "steps": panels.restore_steps(item["panel"])}
                     for item in about],
            runs=[show_run(run) for run in
                  db.rows("SELECT * FROM runs WHERE server_id = ? ORDER BY id DESC LIMIT 20", server["id"])])
    return result


def show_run(run):
    return {**{key: run[key] for key in ("id", "cause", "status", "started_at", "finished_at", "saved")},
            "error": words.say(run["error"])}


@app.get("/api/catalog")
def catalog(_: User):
    return {"panels": panels.catalog(), "decrypt": security.DECRYPT_COMMAND}


@app.get("/api/servers")
def list_servers(_: User):
    return [show_server(server) for server in db.rows("SELECT * FROM servers ORDER BY name COLLATE NOCASE")]


@app.post("/api/servers", status_code=201)
def add_server(body: ServerIn, request: Request, _: User):
    secrets = body.secrets.model_dump(exclude_defaults=True) if body.secrets else {}
    check_source(body.mode, body.panel, body.paths, body.address, secrets)
    ident = db.insert("servers", name=body.name, mode=body.mode, panel=body.panel, paths=json.dumps(body.paths),
                      address=body.address, secrets=security.seal(secrets) if secrets else None,
                      interval_minutes=body.interval_minutes, created_at=db.now())
    server = get_server(ident)
    if body.mode != "agent":
        clock.launch(server, "first")
    return {**show_server(get_server(ident)), **(enrollment(ident, request) if body.mode == "agent" else {})}


@app.post("/api/servers/test")
def test_server(body: ServerIn, _: User):
    """Connects as a backup would, and keeps nothing."""
    secrets = body.secrets.model_dump(exclude_defaults=True) if body.secrets else {}
    check_source(body.mode, body.panel, body.paths, body.address, secrets)
    try:
        if body.mode == "ssh":
            found, _key = sources.ssh_detect(body.address, secrets)
            return {"panels": [panels.describe(i["panel"], i.get("flavour", ""), i.get("version", "")) for i in found]}
        if body.mode == "api":
            with storage.workdir() as work:
                _panel, archive = sources.api_collect(body.model_dump(), secrets, work)
                manifest, _counts = storage.inspect(archive)
                return {"panels": [panels.describe(manifest["panel"], manifest["flavour"], manifest["panel_version"])]}
    except (sources.SourceError, storage.BadArchive) as error:
        raise problem(str(error), status=400) from None
    return {"panels": []}


@app.get("/api/servers/{ident}")
def server_detail(ident: int, _: User):
    return show_server(get_server(ident), full=True)


@app.patch("/api/servers/{ident}")
def edit_server(ident: int, body: ServerPatch, _: User):
    server = get_server(ident)
    given = body.model_dump(exclude_unset=True, exclude={"secrets", "forget_host_key"})
    for key in ("name", "panel", "paths", "address", "enabled", "interval_minutes"):
        if key in given and given[key] is None:
            del given[key]
    stored = security.unseal(server["secrets"])
    if body.secrets:
        # An empty box means "as it was": the web panel never gets a stored secret to send back.
        stored.update({k: v for k, v in body.secrets.model_dump(exclude_unset=True).items() if v != ""})
        # Another way in was chosen: the old key or token must not go on being the one that is used.
        sent = body.secrets.model_fields_set
        if "password" in sent:
            for key in ("private_key", "token"):
                if key not in sent:
                    stored.pop(key, None)
    if server["mode"] != "legacy":
        check_source(server["mode"], given.get("panel", server["panel"]),
                     given.get("paths", json.loads(server["paths"])), given.get("address", server["address"]), stored)
    values = dict(given)
    for key in ("paths", "destinations"):
        if values.get(key) is not None:
            values[key] = json.dumps(values[key])
    if body.secrets:
        values["secrets"] = security.seal(stored)
    if body.forget_host_key or ("address" in given and given["address"] != server["address"]):
        values["host_key"] = None
    if "interval_minutes" in given or given.get("enabled"):
        step = given.get("interval_minutes", server["interval_minutes"]) * 60
        values["next_run_at"] = min(server["next_run_at"], db.now() + step)
    db.update("servers", ident, **values)
    if {"keep_last", "keep_daily", "keep_weekly"} & set(given):
        storage.prune_all()
    return show_server(get_server(ident), full=True)


@app.delete("/api/servers/{ident}")
def remove_server(ident: int, _: User):
    get_server(ident)
    for backup in db.rows("SELECT id, path FROM backups WHERE server_id = ?", ident):
        storage.delete(backup)
    db.execute("DELETE FROM servers WHERE id = ?", ident)
    return {}


@app.post("/api/servers/{ident}/backup", status_code=202)
def backup_now(ident: int, _: User):
    server = get_server(ident)
    if not server["enabled"]:
        raise problem("این سرور متوقف است؛ اول فعالش کن.", status=409)
    if server["mode"] == "legacy":
        raise problem("کلاینت قدیمی فقط سر زمان خودش بکاپ می‌فرستد؛ ایجنت جدید را نصب کن.", status=409)
    if server["mode"] == "agent":
        if not server["token_hash"]:
            raise problem("ایجنت هنوز روی سرور نصب نشده است.", status=409)
        db.update("servers", ident, next_run_at=0)
    elif not clock.launch(server, "manual"):
        raise problem("یک بکاپ همین حالا در حال انجام است.", status=409)
    return {}


def enrollment(ident, request: Request):
    code = random.token_urlsafe(18)
    db.execute("DELETE FROM enrollments WHERE server_id = ?", ident)
    db.execute("INSERT INTO enrollments VALUES (?, ?, ?)", security.token_hash(code), ident,
               db.now() + ENROLL_MINUTES * 60)
    url = db.setting("public_url") or str(request.base_url).rstrip("/")
    settings = config.load()
    pin, curl = "", "curl -fsSL"
    if settings["tls"] == "self":
        cert, key = config.fingerprints()
        # -k turns off the CA check only; curl still refuses any key but this one.
        pin, curl = f" --pin {cert}", f"curl -fsSLk --pinnedpubkey 'sha256//{key}'"
    return {"command": f"{curl} {url}/agent/install.sh | sudo bash -s -- --hub {url} --code {code}{pin}",
            "expires_at": db.now() + ENROLL_MINUTES * 60, "insecure": url.startswith("http://")}


@app.post("/api/servers/{ident}/enroll")
def enroll_again(ident: int, request: Request, _: User):
    if get_server(ident)["mode"] not in ("agent", "legacy"):
        raise problem("این سرور به ایجنت نیاز ندارد.", status=409)
    return enrollment(ident, request)


# ------------------------------------------------------------------ backups

def get_backup(ident: int):
    backup = db.one("SELECT * FROM backups WHERE id = ?", ident)
    if not backup:
        raise problem("این بکاپ پیدا نشد.", status=404)
    return backup


def show_backup(row):
    result = {key: row[key] for key in ("id", "server_id", "engine", "size", "sha256", "created_at", "checked_at")}
    result.update(panels.describe(row["panel"], row["flavour"], row["panel_version"]), pinned=bool(row["pinned"]),
                  server=row["server"], counts=json.loads(row["counts"]), notes=json.loads(row["notes"]))
    result["deliveries"] = db.rows(
        "SELECT t.name, t.kind, d.status, d.error, d.finished_at, d.parts_done, d.parts_total FROM deliveries d "
        "JOIN destinations t ON t.id = d.destination_id WHERE d.id IN "
        "(SELECT MAX(id) FROM deliveries WHERE backup_id = ? GROUP BY destination_id)", row["id"])
    for item in result["deliveries"]:
        item["error"] = words.say(item["error"])
    return result


@app.get("/api/backups")
def list_backups(_: User, server: int | None = None, panel: str = "", q: str = "", page: int = 1, size: int = 20):
    where, args = ["1 = 1"], []
    if server:
        where.append("b.server_id = ?")
        args.append(server)
    if panel:
        where.append("b.panel = ?")
        args.append(panel)
    if q:
        where.append("s.name LIKE ? ESCAPE '\\'")
        args.append("%" + re.sub(r"([\\%_])", r"\\\1", q) + "%")
    source = f"FROM backups b JOIN servers s ON s.id = b.server_id WHERE {' AND '.join(where)}"
    size = max(1, min(size, 100))
    rows = db.rows(f"SELECT b.*, s.name AS server {source} ORDER BY b.created_at DESC, b.id DESC LIMIT ? OFFSET ?",
                   *args, size, (max(page, 1) - 1) * size)
    return {"rows": [show_backup(row) for row in rows], "total": db.value(f"SELECT COUNT(*) {source}", *args)}


@app.get("/api/backups/{ident}/download")
def download(ident: int, _: User, part: Literal["all", "db"] = "all"):
    backup = get_backup(ident)
    path = storage.backup_path(backup)
    if not path.exists():
        raise problem("فایل این بکاپ روی دیسک نیست.", status=404)
    if part == "all":
        return FileResponse(path, filename=path.name, media_type="application/gzip")
    target = storage.folder("tmp") / f"download-{random.token_hex(8)}"
    name = storage.extract_database(backup, target)
    if not name:
        raise problem("این بکاپ دیتابیس جدا ندارد.", status=404)
    return FileResponse(target, filename=f"{path.name[:-7]}-{name}", media_type="application/octet-stream",
                        background=BackgroundTask(target.unlink, missing_ok=True))


class BackupPatch(BaseModel):
    pinned: bool


@app.patch("/api/backups/{ident}")
def pin_backup(ident: int, body: BackupPatch, _: User):
    get_backup(ident)
    db.update("backups", ident, pinned=int(body.pinned))
    return {}


@app.delete("/api/backups/{ident}")
def remove_backup(ident: int, _: User):
    storage.delete(get_backup(ident))
    return {}


@app.post("/api/backups/{ident}/verify")
def verify_backup(ident: int, _: User):
    backup = get_backup(ident)
    path = storage.backup_path(backup)
    try:
        if not path.exists() or agent.sha256_file(path) != backup["sha256"]:
            raise storage.BadArchive("فایل روی دیسک با نسخه‌ی اول فرق دارد")
        storage.inspect(path)
    except storage.BadArchive as error:
        raise problem(f"بکاپ سالم نیست: {error}", status=409) from None
    db.update("backups", ident, checked_at=db.now())
    return {}


class SendIn(BaseModel):
    destination_id: int


@app.post("/api/backups/{ident}/send", status_code=202)
def send_backup(ident: int, body: SendIn, _: User):
    backup = get_backup(ident)
    target = db.one("SELECT * FROM destinations WHERE id = ?", body.destination_id)
    if not target:
        raise problem("این مقصد پیدا نشد.", status=404)
    if not target["enabled"]:
        raise problem("این مقصد غیرفعال است.", status=409)
    worker.queue_delivery(target["id"], backup["server_id"], backup["panel"], ident, manual=1)
    return {}


# ------------------------------------------------------------------ destinations

class DestinationIn(BaseModel):
    kind: Literal["bale", "telegram"]
    name: Text
    token: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9:_-]{10,200}$")]
    chat_id: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^(-?\d{1,20}|@\w{3,64})$")]
    proxy: Long = ""
    every_minutes: int = Field(60, ge=1, le=10080)
    encrypt: bool = True
    discreet: bool = True
    alerts: bool = True
    archive_password: str = Field("", max_length=200)


class DestinationPatch(BaseModel):
    name: Text | None = None
    token: str | None = Field(None, max_length=200)
    chat_id: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^(-?\d{1,20}|@\w{3,64})$")] | None = None
    proxy: Long | None = None
    enabled: bool | None = None
    every_minutes: int | None = Field(None, ge=1, le=10080)
    encrypt: bool | None = None
    discreet: bool | None = None
    alerts: bool | None = None


def show_destination(row):
    result = {key: row[key] for key in ("id", "kind", "name", "chat_id", "every_minutes", "last_ok_at")}
    result["last_error"] = words.say(row["last_error"])
    result.update({key: bool(row[key]) for key in ("enabled", "encrypt", "discreet", "alerts")})
    result["proxy"] = security.unseal(row["secrets"]).get("proxy", "")
    result["sent"] = db.value("SELECT COUNT(*) FROM deliveries WHERE destination_id = ? AND status = 'ok'", row["id"])
    result["pending"] = db.value("SELECT COUNT(*) FROM deliveries WHERE destination_id = ? AND status = 'pending'", row["id"])
    return result


def check_proxy(proxy):
    if proxy and not re.match(r"^(https?|socks5h?)://[^\s/]+$", proxy):
        raise problem("پروکسی باید مثل socks5://127.0.0.1:1080 باشد.", "proxy")


def archive_password_set():
    return bool(db.setting("archive_password"))


def set_archive_password(password):
    if len(password) < 10:
        raise problem("رمز آرشیو حداقل ۱۰ حرف است.", "archive_password")
    db.set_setting("archive_password", security.seal({"password": password}))


@app.get("/api/destinations")
def list_destinations(_: User):
    return [show_destination(row) for row in db.rows("SELECT * FROM destinations ORDER BY id")]


class Discover(BaseModel):
    kind: Literal["bale", "telegram"]
    token: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9:_-]{10,200}$")]
    proxy: Long = ""


@app.post("/api/destinations/discover")
def discover(body: Discover, _: User):
    check_proxy(body.proxy)
    bot = destinations.Bot(body.kind, body.token, body.proxy)
    try:
        info = bot.call("getMe") or {}
        return {"bot": info.get("username", ""), "chats": bot.chats()}
    except destinations.SendError as error:
        raise problem(str(error), "token", 400) from None


@app.post("/api/destinations", status_code=201)
def add_destination(body: DestinationIn, _: User):
    check_proxy(body.proxy)
    if body.encrypt and not archive_password_set() and not body.archive_password:
        raise problem("برای ارسال رمزدار، رمز آرشیو را تعیین کن.", "archive_password")
    try:
        destinations.Bot(body.kind, body.token, body.proxy).message(body.chat_id, words.say("✅ این گفتگو برای دریافت بکاپ‌ها وصل شد."))
    except destinations.SendError as error:
        raise problem(f"پیام آزمایشی نرسید: {error}", "chat_id", 400) from None
    if body.encrypt and body.archive_password:
        set_archive_password(body.archive_password)
    ident = db.insert("destinations", kind=body.kind, name=body.name, chat_id=body.chat_id,
                      secrets=security.seal({"token": body.token, "proxy": body.proxy}),
                      every_minutes=body.every_minutes, encrypt=int(body.encrypt), discreet=int(body.discreet),
                      alerts=int(body.alerts), last_ok_at=db.now(), created_at=db.now())
    return show_destination(get_destination(ident))


def get_destination(ident: int):
    row = db.one("SELECT * FROM destinations WHERE id = ?", ident)
    if not row:
        raise problem("این مقصد پیدا نشد.", status=404)
    return row


@app.patch("/api/destinations/{ident}")
def edit_destination(ident: int, body: DestinationPatch, _: User):
    row = get_destination(ident)
    given = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    stored = security.unseal(row["secrets"])
    if "proxy" in given:
        check_proxy(given["proxy"])
        stored["proxy"] = given.pop("proxy")
    if given.pop("token", ""):
        if not re.match(r"^[A-Za-z0-9:_-]{10,200}$", body.token.strip()):
            raise problem("توکن ربات درست نیست.", "token")
        stored["token"] = body.token.strip()
    if given.get("encrypt") and not archive_password_set():
        raise problem("اول رمز آرشیو را در تنظیمات تعیین کن.", "encrypt")
    values = {k: int(v) if isinstance(v, bool) else v for k, v in given.items()}
    db.update("destinations", ident, secrets=security.seal(stored), last_error=None, **values)
    return show_destination(get_destination(ident))


@app.delete("/api/destinations/{ident}")
def remove_destination(ident: int, _: User):
    get_destination(ident)
    for row in db.rows("SELECT id FROM deliveries WHERE destination_id = ? AND status = 'pending'", ident):
        worker.clear_outbox(row["id"])
    db.execute("DELETE FROM destinations WHERE id = ?", ident)
    return {}


@app.post("/api/destinations/{ident}/test")
def test_destination(ident: int, _: User):
    row = get_destination(ident)
    try:
        destinations.bot_for(row).message(row["chat_id"], words.say("✅ پیام آزمایشی بکاپ هاب"))
    except destinations.SendError as error:
        db.update("destinations", ident, last_error=str(error))
        raise problem(str(error), status=400) from None
    db.update("destinations", ident, last_ok_at=db.now(), last_error=None)
    return {}


# ------------------------------------------------------------------ overview and settings

@app.get("/api/overview")
def overview(_: User):
    servers = list_servers(_)
    day = db.now() - 86400
    return {
        "servers": {state: sum(s["status"] == state for s in servers)
                    for state in ("ok", "late", "failing", "waiting", "paused")},
        "total_servers": len(servers),
        "attention": [s for s in servers if s["status"] in ("late", "failing")],
        "backups_day": db.value("SELECT COUNT(*) FROM backups WHERE created_at > ?", day),
        "backups_total": db.value("SELECT COUNT(*) FROM backups"),
        "sent_day": db.value("SELECT COUNT(*) FROM deliveries WHERE status = 'ok' AND finished_at > ?", day),
        "send_failed_day": db.value("SELECT COUNT(*) FROM deliveries WHERE status = 'failed' AND finished_at > ?", day),
        "destinations": db.value("SELECT COUNT(*) FROM destinations WHERE enabled = 1"),
        "storage": storage.usage(), "series": storage.series(),
        "recent": [show_backup(row) for row in db.rows(
            "SELECT b.*, s.name AS server FROM backups b JOIN servers s ON s.id = b.server_id ORDER BY b.created_at DESC LIMIT 6")],
    }


class SettingsIn(BaseModel):
    interval_minutes: int | None = Field(None, ge=1, le=10080)
    keep_last: int | None = Field(None, ge=1, le=10000)
    keep_daily: int | None = Field(None, ge=0, le=3650)
    keep_weekly: int | None = Field(None, ge=0, le=520)
    public_url: Long | None = None
    legacy_enabled: bool | None = None
    language: Literal["en", "fa"] | None = None
    archive_password: str | None = Field(None, max_length=200)


def show_settings():
    keys = ("interval_minutes", "keep_last", "keep_daily", "keep_weekly", "public_url", "legacy_enabled", "language")
    return {**{key: db.setting(key) for key in keys}, "archive_password_set": archive_password_set(),
            "legacy_ready": bool(db.setting("legacy_token_hash")), "version": agent.AGENT_VERSION,
            "tls": config.load()["tls"]}


@app.get("/api/settings")
def read_settings(_: User):
    return show_settings()


@app.patch("/api/settings")
def write_settings(body: SettingsIn, _: User):
    given = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if given.get("public_url"):
        # It ends up in a shell command that the operator pastes as root.
        if not re.fullmatch(r"https?://[A-Za-z0-9.\-\[\]:]+(/[A-Za-z0-9._~/-]*)?", given["public_url"]):
            raise problem("آدرس باید مثل https://backup.example.com باشد.", "public_url")
        given["public_url"] = given["public_url"].rstrip("/")
    if "archive_password" in given:
        set_archive_password(given.pop("archive_password"))
    for key, data in given.items():
        db.set_setting(key, data)
    if {"keep_last", "keep_daily", "keep_weekly"} & set(given):
        storage.prune_all()
    return show_settings()


# ------------------------------------------------------------------ agents

def current_agent(request: Request):
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    server = token and db.one("SELECT * FROM servers WHERE token_hash = ? AND mode = 'agent'", security.token_hash(token))
    if scheme != "Bearer" or not server:
        raise HTTPException(401, "unknown agent")
    return server


Agent = Annotated[dict, Depends(current_agent)]


class Found(BaseModel):
    panel: str = Field(max_length=40)
    version: str = Field("", max_length=40)
    flavour: str = Field("", max_length=40)


class Poll(BaseModel):
    agent_version: str = Field("", max_length=20)
    hostname: str = Field("", max_length=100)
    panels: list[Found] = Field([], max_length=40)


class Enroll(Poll):
    code: str = Field(max_length=100)


@app.get("/agent/install.sh")
def install_script():
    return PlainTextResponse((Path(__file__).parent / "agent-install.sh").read_text(encoding="utf-8"))


@app.get("/agent/agent.py")
def agent_file():
    return PlainTextResponse(Path(agent.__file__).read_text(encoding="utf-8"))


@app.post("/agent/v2/enroll")
def agent_enroll(body: Enroll, request: Request):
    codes.check(client_ip(request))
    with db.tx():
        code = db.one("SELECT * FROM enrollments WHERE code_hash = ? AND expires_at > ?",
                      security.token_hash(body.code), db.now())
        if not code:
            codes.fail(client_ip(request))
            raise HTTPException(403, "the code is wrong or has expired; make a new command in the web panel")
        db.execute("DELETE FROM enrollments WHERE code_hash = ?", code["code_hash"])
        token = security.new_token()
        db.update("servers", code["server_id"], mode="agent", token_hash=security.token_hash(token),
                  hostname=body.hostname, agent_version=body.agent_version, last_seen=db.now(), next_run_at=0,
                  detected=json.dumps([item.model_dump() for item in body.panels]))
    return {"token": token, "name": get_server(code["server_id"])["name"]}


@app.post("/agent/v2/poll")
def agent_poll(body: Poll, server: Agent):
    lost = worker.running(server["id"])
    if lost:  # an agent does one thing at a time, so it never asks for work while it is working
        worker.add_result(lost["id"], error="ایجنت وسط بکاپ قطع شد")
        worker.finish_run(lost["id"])
        server = get_server(server["id"])
    db.update("servers", server["id"], last_seen=db.now(), hostname=body.hostname, agent_version=body.agent_version,
              detected=json.dumps([item.model_dump() for item in body.panels]))
    answer = {"poll_seconds": 15}
    if server["enabled"] and server["next_run_at"] <= db.now():
        cause = "manual" if server["next_run_at"] == 0 and server["last_ok_at"] else "schedule"
        answer["task"] = {"run_id": worker.start_run(server, cause), "panel": server["panel"],
                          "paths": json.loads(server["paths"])}
    return answer


def own_run(server, run_id):
    run = db.one("SELECT * FROM runs WHERE id = ? AND server_id = ? AND status = 'running'", run_id, server["id"])
    if not run:
        raise HTTPException(409, "this run is closed")
    return run["id"]


async def save_stream(request: Request, target):
    limit = await run_in_threadpool(db.setting, "max_upload_mb") * 1024 * 1024
    size, digest = 0, hashlib.sha256()
    with open(target, "wb") as sink:
        async for block in request.stream():
            size += len(block)
            if size > limit:
                raise HTTPException(413, "the archive is larger than the hub accepts")
            digest.update(block)
            await run_in_threadpool(sink.write, block)
    return digest.hexdigest()


@app.put("/agent/v2/backup")
async def agent_backup(request: Request, server: Agent):
    run_id = await run_in_threadpool(own_run, server, request.headers.get("x-run-id", ""))
    target = storage.folder("tmp") / f"upload-{random.token_hex(8)}"
    try:
        if await save_stream(request, target) != request.headers.get("x-backup-sha256", "").lower():
            raise HTTPException(500, "the upload did not arrive whole")  # 5xx: the agent tries again
        try:
            ident, new = await run_in_threadpool(worker.receive, server, run_id, target)
        except storage.BadArchive as error:
            raise HTTPException(422, str(error)) from None
        return {"id": ident, "new": new}
    finally:
        target.unlink(missing_ok=True)


class Failure(BaseModel):
    run_id: int
    panel: str = Field(max_length=40)
    error: str = Field(max_length=600)


@app.post("/agent/v2/failure")
def agent_failure(body: Failure, server: Agent):
    worker.add_result(own_run(server, body.run_id), error=f"{panels.title(body.panel)}: {body.error}")
    return {}


class Done(BaseModel):
    run_id: int


@app.post("/agent/v2/done")
def agent_done(body: Done, server: Agent):
    worker.finish_run(own_run(server, body.run_id))
    return {}


# ------------------------------------------------------------------ clients of the old version

def legacy_token(token):
    stored = db.setting("legacy_token_hash")
    return bool(db.setting("legacy_enabled") and stored and random.compare_digest(security.token_hash(token), stored))


def legacy_server(token, address, request):
    if not legacy_token(token):
        codes.fail(client_ip(request))
        raise HTTPException(403, "invalid token")
    try:
        address = str(ipaddress.ip_address((address or client_ip(request)).strip()))
    except ValueError:
        raise HTTPException(400, "invalid server_ip") from None
    with db.tx():
        server = db.one("SELECT * FROM servers WHERE address = ? AND mode IN ('legacy', 'agent')", address)
        if not server:
            ident = db.insert("servers", name=address, mode="legacy", panel="xui", address=address,
                              interval_minutes=db.setting("interval_minutes"), created_at=db.now())
            server = get_server(ident)
        db.update("servers", server["id"], last_seen=db.now())
    return server


@legacy_app.post("/upload")
@app.post("/upload")
def legacy_upload(request: Request, token: str = "", server_ip: Annotated[str, Form()] = "",
                  file: Annotated[UploadFile, File()] = None):
    codes.check(client_ip(request))
    server = legacy_server(token, server_ip, request)
    if server["mode"] == "agent" or not server["enabled"]:  # replaced by the new agent, or paused
        return {"ok": True, "ignored": True}
    if file is None:
        raise HTTPException(400, "file missing")
    with storage.workdir() as work:
        raw, archive = os.path.join(work, "x-ui.db"), os.path.join(work, "legacy.tar.gz")
        with open(raw, "wb") as sink:
            while block := file.file.read(1 << 20):
                sink.write(block)
        storage.wrap_database("xui", "x-ui.db", raw, archive, engine="sqlite")
        with db.tx():
            if worker.running(server["id"]):
                raise HTTPException(409, "another upload is being saved")
            run_id = worker.start_run(server, "legacy")
        try:
            worker.receive(server, run_id, archive)
        except storage.BadArchive as error:
            return JSONResponse({"ok": False, "error": str(error)}, 400)
        finally:
            worker.finish_run(run_id)
    return {"ok": True, "server_ip": server["address"]}


class Heartbeat(BaseModel):
    token: str = Field("", max_length=200)
    server_ip: str = Field("", max_length=60)


@legacy_app.post("/api/heartbeat")
def legacy_heartbeat(body: Heartbeat, request: Request):
    codes.check(client_ip(request))
    legacy_server(body.token, body.server_ip, request)
    return {"ok": True}


# ------------------------------------------------------------------ the web panel's files

@app.get("/api/{rest:path}")
def no_api(rest: str):
    raise problem("پیدا نشد.", status=404)


@lru_cache(maxsize=16)
def packed(path, _stamp):
    return gzip.compress(Path(path).read_bytes(), 9)


@app.get("/{path:path}")
def page(path: str, request: Request):
    target = (STATIC / path).resolve()
    if path and target.is_file() and target.is_relative_to(STATIC.resolve()):
        cache = {"Cache-Control": "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"}
        kind = {".js": "text/javascript", ".css": "text/css"}.get(target.suffix)
        if kind and "gzip" in request.headers.get("accept-encoding", ""):
            return Response(packed(str(target), target.stat().st_mtime), media_type=kind,
                            headers={**cache, "Content-Encoding": "gzip", "Vary": "Accept-Encoding"})
        return FileResponse(target, headers=cache, media_type=kind)
    if path.startswith("assets/") or not (STATIC / "index.html").exists():
        raise HTTPException(404, "not found")
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})
