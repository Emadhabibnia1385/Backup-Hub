"""Backups the hub fetches itself: over SSH (every panel) or from the panel's own API (x-ui family, S-UI)."""
import base64
import hashlib
import json
import os
import shlex
from pathlib import Path

import httpx
import paramiko

from . import agent, storage

# Newest first. 3x-ui moved the export under /panel/api; v2.6 and older, and the other forks, differ.
XUI_PATHS = ("/panel/api/server/getDb", "/xui/API/server/getDb", "/server/getDb")


class SourceError(Exception):
    """Shown to the operator."""


# ------------------------------------------------------------------ SSH

class _Pinned(paramiko.MissingHostKeyPolicy):
    """The first connection records the host key; after that only the same key is accepted."""

    def __init__(self, known):
        self.known, self.seen = known, None

    def missing_host_key(self, client, hostname, key):
        self.seen = "SHA256:" + base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode().rstrip("=")
        if self.known and self.known != self.seen:
            raise SourceError("کلید SSH سرور عوض شده است. اگر سرور را دوباره نصب کرده‌ای، کلید ذخیره‌شده را پاک کن.")


REMOTE_TMP = "/var/tmp"  # not /tmp, which is often small and in memory


def _ssh(address, secrets, host_key):
    host, _, port = address.rpartition(":") if address.count(":") == 1 else (address, "", "")
    policy = _Pinned(host_key)
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(policy)
    options = {"username": secrets.get("username") or "root", "port": int(port or 22), "timeout": 20,
               "banner_timeout": 20, "auth_timeout": 20, "allow_agent": False, "look_for_keys": False}
    try:
        if secrets.get("private_key"):
            options["pkey"] = _load_key(secrets["private_key"], secrets.get("password") or None)
        else:
            options["password"] = secrets.get("password", "")
        client.connect(host, **options)
    except SourceError:
        client.close()
        raise
    except paramiko.AuthenticationException:
        client.close()
        raise SourceError("نام کاربری، رمز یا کلید SSH درست نیست.") from None
    except (paramiko.SSHException, OSError, EOFError) as error:
        client.close()
        raise SourceError(f"اتصال SSH برقرار نشد: {error}") from None
    return client, policy.seen


def _load_key(text, password):
    import io
    for kind in (paramiko.Ed25519Key, paramiko.ECDSAKey, paramiko.RSAKey):
        try:
            return kind.from_private_key(io.StringIO(text), password=password)
        except (paramiko.SSHException, ValueError):
            continue
    raise SourceError("کلید خصوصی SSH خوانده نشد.")


def _exec(client, command, stdin=None, sink=None, timeout=1800):
    channel = client.get_transport().open_session(timeout=30)
    channel.settimeout(timeout)
    channel.exec_command(command)
    if stdin:
        channel.sendall(stdin)
    channel.shutdown_write()
    out = bytearray()
    while block := channel.recv(1 << 16):
        if sink:
            sink.write(block)
        else:
            out += block
    err = b""
    while block := channel.recv_stderr(1 << 16):
        err += block
    return channel.recv_exit_status(), out.decode("utf-8", "replace"), err.decode("utf-8", "replace").strip()


def ssh_detect(address, secrets, host_key=None):
    client, seen = _ssh(address, secrets, host_key)
    try:
        sudo = "" if (secrets.get("username") or "root") == "root" else "sudo -n "
        code, out, err = _exec(client, f"{sudo}python3 - detect", Path(agent.__file__).read_bytes(), timeout=90)
        if code != 0:
            raise SourceError(_remote_problem(err))
        return json.loads(out), seen
    except (paramiko.SSHException, OSError, ValueError) as error:
        raise SourceError(f"اجرای دستور روی سرور ناموفق بود: {error}") from None
    finally:
        client.close()


def _remote_problem(err):
    if "sudo" in err and "password" in err:
        return "کاربر SSH باید root باشد یا sudo بدون رمز داشته باشد."
    if "python3" in err and "not found" in err:
        return "روی سرور python3 نصب نیست."
    return f"اجرای دستور روی سرور ناموفق بود: {(err.splitlines() or ['بدون پیام'])[-1][:300]}"


def ssh_collect(server, secrets, work):
    """Runs the agent file on the server without installing anything. Yields (panel, local archive, error)."""
    client, seen = _ssh(server["address"], secrets, server["host_key"])
    sudo = "" if (secrets.get("username") or "root") == "root" else "sudo -n "
    remote = ""
    try:
        code, out, err = _exec(client, f"{sudo}mktemp -d {REMOTE_TMP}/backup-hub.XXXXXXXX", timeout=60)
        remote = out.strip()
        if code != 0 or not remote.startswith(f"{REMOTE_TMP}/backup-hub."):
            remote = ""
            raise SourceError(_remote_problem(err))
        paths = base64.b64encode(server["paths"].encode()).decode()
        command = f"{sudo}python3 - collect --panel {shlex.quote(server['panel'])} --out {remote} --paths {paths}"
        code, out, err = _exec(client, command, Path(agent.__file__).read_bytes())
        if code != 0:
            raise SourceError(_remote_problem(err))
        answer = json.loads(out)
        for item in answer["results"]:
            if item["error"]:
                yield item["panel"], None, item["error"]
                continue
            local = os.path.join(work, "ssh.tar.gz")
            with open(local, "wb") as sink:
                code, _, err = _exec(client, f"{sudo}cat {shlex.quote(item['archive'])}", sink=sink)
            if code != 0:
                yield item["panel"], None, _remote_problem(err)
            else:
                yield item["panel"], local, ""
        server["host_key"], server["found"] = seen, answer["panels"]
    except (paramiko.SSHException, OSError, ValueError, KeyError) as error:
        raise SourceError(f"ارتباط SSH وسط کار قطع شد: {error}") from None
    finally:
        try:
            if remote:
                _exec(client, f"{sudo}rm -rf {remote}", timeout=60)
        except Exception:
            pass
        client.close()


# ------------------------------------------------------------------ API

def _base(address):
    address = address.strip().rstrip("/")
    return address if address.startswith(("http://", "https://")) else "https://" + address


def _download(client, url, target, headers):
    """True when the answer is a database. Panels answer errors with HTTP 200 and JSON or HTML."""
    with client.stream("GET", url, headers=headers) as response:
        if response.status_code != 200:
            return False
        with open(target, "wb") as sink:
            for block in response.iter_bytes(1 << 16):
                sink.write(block)
    with open(target, "rb") as handle:
        head = handle.read(16)
    return head == agent.SQLITE_MAGIC or head.startswith(b"PGDMP")


def _xui_login(client, base, secrets):
    form = {"username": secrets.get("username", ""), "password": secrets.get("password", "")}
    if secrets.get("two_factor"):
        form["twoFactorCode"] = form["loginSecret"] = secrets["two_factor"]
    headers, modern = {"X-Requested-With": "XMLHttpRequest"}, False
    token = client.get(base + "/csrf-token")
    if token.status_code == 200:
        try:
            body = token.json()
            value = body.get("obj") if isinstance(body, dict) else None
            if isinstance(value, str) and value:
                headers["X-CSRF-Token"], modern = value, True
        except ValueError:
            pass
    answer = client.post(base + "/login", data=form, headers=headers)
    try:
        good = answer.json().get("success") is True
    except (ValueError, AttributeError):
        raise SourceError("آدرس پنل درست نیست؛ مسیر مخفی (web base path) را هم در آدرس بنویس.") from None
    if not good:
        raise SourceError("پنل نام کاربری یا رمز را قبول نکرد.")
    return modern


def api_collect(server, secrets, work):
    """Returns (panel, archive)."""
    base, panel = _base(server["address"]), server["panel"]
    raw = os.path.join(work, "api.db")
    try:
        with httpx.Client(verify=not secrets.get("insecure"), timeout=httpx.Timeout(30, read=300),
                          follow_redirects=False) as client:
            if panel == "sui":
                if not _download(client, base + "/apiv2/getdb", raw, {"Token": secrets.get("token", "")}):
                    raise SourceError("S-UI دیتابیس را نداد؛ آدرس و توکن API را بررسی کن.")
                flavour, version, name = "", "", "s-ui.db"
            else:
                headers, version = {}, "2"
                if secrets.get("token"):
                    headers, version = {"Authorization": "Bearer " + secrets["token"]}, "3"
                elif _xui_login(client, base, secrets):
                    version = "3"
                path = next((p for p in XUI_PATHS if _download(client, base + p, raw, headers)), None)
                if not path:
                    raise SourceError("پنل دیتابیس را نداد؛ آدرس، توکن و سطح دسترسی آن را بررسی کن.")
                flavour = "alireza-x-ui" if path == XUI_PATHS[1] else "3x-ui"
                version = "" if flavour != "3x-ui" else version
                name = "x-ui.db"
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        reason = str(error) or type(error).__name__
        if "CERTIFICATE" in reason.upper():
            raise SourceError("گواهی TLS پنل معتبر نیست. اگر گواهی خودامضا داری، گزینه‌اش را روشن کن.") from None
        raise SourceError(f"پنل جواب نداد: {reason}") from None
    with open(raw, "rb") as handle:
        postgres = handle.read(5) == b"PGDMP"
    if postgres:
        name = name.replace(".db", ".dump")
    target = os.path.join(work, "api.tar.gz")
    storage.wrap_database(panel, name, raw, target, flavour=flavour, panel_version=version,
                          engine="postgresql" if postgres else "sqlite",
                          notes=["only the database: the panel's API does not give certificates and settings files"])
    return panel, target
