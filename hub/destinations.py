"""Bale and Telegram. Bale's bot API follows Telegram's, so one client serves both."""
import json
import os
import re
import time
from datetime import datetime

import httpx

from . import db, panels, security, storage, words

KINDS = {
    "bale": {"api": "https://tapi.bale.ai"},
    "telegram": {"api": "https://api.telegram.org"},
}
PART_SIZE = 45 * 1024 * 1024  # both refuse files above 50 MB
MAX_ATTEMPTS = 8


class SendError(Exception):
    def __init__(self, message, retry_after=0, fatal=False):
        super().__init__(message)
        self.retry_after, self.fatal = retry_after, fatal


def api_root(kind):
    return os.environ.get(f"HUB_{kind.upper()}_API", KINDS[kind]["api"])


class Bot:
    def __init__(self, kind, token, proxy=""):
        self.kind, self.token, self.proxy = kind, token, proxy

    def call(self, method, data=None, files=None, timeout=30):
        try:
            with httpx.Client(proxy=self.proxy or None, timeout=httpx.Timeout(timeout, connect=20)) as client:
                answer = client.post(f"{api_root(self.kind)}/bot{self.token}/{method}", data=data, files=files)
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
            # The token is part of the address, so an exception's text must not reach the log as it is.
            text = (str(error) or type(error).__name__).replace(self.token, "***")
            raise SendError(f"پیام‌رسان جواب نداد: {text}") from None
        try:
            body = answer.json()
        except ValueError:
            body = {}
        if answer.status_code == 200 and body.get("ok"):
            return body.get("result")
        code = body.get("error_code") or answer.status_code
        detail = str(body.get("description") or f"HTTP {answer.status_code}")[:200]
        retry = int((body.get("parameters") or {}).get("retry_after") or 0)
        if code == 429:
            raise SendError("محدودیت تعداد ارسال", retry_after=(retry or 30) + 2)
        if code in (401, 404):
            raise SendError("توکن ربات درست نیست", fatal=True)
        raise SendError(detail, fatal=code in (400, 403))

    def message(self, chat_id, text):
        return self.call("sendMessage", {"chat_id": chat_id, "text": text[:4000]})

    def document(self, chat_id, name, handle, caption):
        return self.call("sendDocument", {"chat_id": chat_id, "caption": caption[:1000]},
                         {"document": (name, handle, "application/octet-stream")}, timeout=600)

    def chats(self):
        """Chats that wrote to the bot lately, newest first, so nobody has to look up a chat id."""
        found = {}
        for item in self.call("getUpdates", {"limit": 100, "timeout": 0}) or []:
            for part in item.values():
                chat = part.get("chat") if isinstance(part, dict) else None
                if chat and "id" in chat:
                    name = chat.get("title") or " ".join(
                        filter(None, [chat.get("first_name"), chat.get("last_name")])) or chat.get("username") or ""
                    found.pop(chat["id"], None)
                    found[chat["id"]] = {"id": str(chat["id"]), "name": name, "type": chat.get("type", "")}
        return list(reversed(found.values()))


def bot_for(destination):
    secrets = security.unseal(destination["secrets"])
    return Bot(destination["kind"], secrets["token"], secrets.get("proxy", ""))


def jalali(stamp):
    moment = datetime.fromtimestamp(stamp, storage.TEHRAN)
    gy, gm, gd = moment.year, moment.month, moment.day
    offsets = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = 355666 + 365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400 + gd + offsets[gm - 1]
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    jm, jd = (1 + days // 31, 1 + days % 31) if days < 186 else (7 + (days - 186) // 30, 1 + (days - 186) % 30)
    return f"{jy}/{jm:02d}/{jd:02d} {moment:%H:%M}"


def when(stamp):
    """Tehran time; the Persian calendar in Persian, the Gregorian in English."""
    if words.language() == "fa":
        return jalali(stamp)
    return datetime.fromtimestamp(stamp, storage.TEHRAN).strftime("%Y-%m-%d %H:%M")


def plain(text):
    """Both apps may read * _ ` [ as formatting."""
    return re.sub(r"[*_`\[\]]", " ", text)


def file_size(size):
    return f"{size / 1048576:.1f} MB" if size >= 1048576 else f"{size / 1024:.0f} KB"


def caption(destination, server, backup, digest, part, parts, encrypted):
    lines = [f"🗄 {plain(server['name'])}", f"🕒 {when(backup['created_at'])}", f"📦 {file_size(backup['size'])}"]
    if not destination["discreet"]:
        about = panels.describe(backup["panel"], backup["flavour"], backup["panel_version"])
        lines.insert(1, "⚙️ " + " ".join(filter(None, [about["title"], about["version"]])))
        counts = json.loads(backup["counts"])
        for key, label in (("users", "کاربر"), ("clients", "کلاینت"), ("inbounds", "اینباند")):
            if key in counts:
                lines.append(f"👥 {counts[key]} {words.say(label)}")
    if encrypted:
        lines.append(words.say("🔒 رمزدار"))
    if parts > 1:
        lines.append(words.say("🧩 بخش {part} از {parts}").format(part=part, parts=parts))
    if part == parts:
        lines.append(f"SHA-256: {digest}")
    return "\n".join(lines)


def prepare(delivery, destination, backup):
    """The file to send. An encrypted copy is kept until every part has arrived: another copy has another
    salt, and parts of two copies do not join."""
    source = storage.backup_path(backup)
    if not destination["encrypt"]:
        return source
    target = storage.folder("outbox") / f"{delivery['id']}-{backup['id']}.enc"
    if not target.exists():
        if delivery["parts_done"]:
            db.update("deliveries", delivery["id"], parts_done=0)
            delivery["parts_done"] = 0
        password = security.unseal(db.setting("archive_password")).get("password")
        if not password:
            raise SendError("رمز آرشیو در تنظیمات تعیین نشده است", fatal=True)
        partial = target.with_suffix(".part")
        security.encrypt_file(source, partial, password)
        os.replace(partial, target)
    return target


class _Slice:
    """One part of a file, read as it is sent, so a large backup never sits in memory."""

    def __init__(self, path, start, length):
        self.handle = open(path, "rb")
        self.start, self.length, self.at = start, length, 0
        self.handle.seek(start)

    def read(self, size=-1):
        left = self.length - self.at
        block = self.handle.read(left if size is None or size < 0 else min(size, left))
        self.at += len(block)
        return block

    def seek(self, offset, whence=0):
        self.at = {0: 0, 1: self.at, 2: self.length}[whence] + offset
        self.handle.seek(self.start + self.at)
        return self.at

    def tell(self):
        return self.at

    def close(self):
        self.handle.close()


def send_backup(delivery):
    """Sends what is left of a delivery. Every part that arrives is recorded, so a retry goes on from there."""
    from .agent import sha256_file
    destination = db.one("SELECT * FROM destinations WHERE id = ?", delivery["destination_id"])
    server = db.one("SELECT * FROM servers WHERE id = ?", delivery["server_id"])
    backup = db.one("SELECT * FROM backups WHERE id = ?", delivery["backup_id"])
    if not backup or not storage.backup_path(backup).exists():
        raise SendError("این بکاپ دیگر روی هاب نیست", fatal=True)
    path = prepare(delivery, destination, backup)
    size, digest = path.stat().st_size, sha256_file(path)
    parts = max(1, -(-size // PART_SIZE))
    db.update("deliveries", delivery["id"], parts_total=parts)
    bot = bot_for(destination)
    stamp = datetime.fromtimestamp(backup["created_at"], storage.TEHRAN).strftime("%Y%m%d-%H%M%S")
    prefix = f"backup-{server['id']}" if destination["discreet"] else f"{backup['panel']}-{server['id']}"
    name = f"{prefix}-{stamp}.tar.gz" + (".enc" if destination["encrypt"] else "")
    for index in range(delivery["parts_done"], parts):
        part = _Slice(path, index * PART_SIZE, min(PART_SIZE, size - index * PART_SIZE))
        try:
            bot.document(destination["chat_id"], name if parts == 1 else f"{name}.part{index + 1:02d}", part,
                         caption(destination, server, backup, digest, index + 1, parts, destination["encrypt"]))
        finally:
            part.close()
        db.update("deliveries", delivery["id"], parts_done=index + 1)
        if index + 1 < parts:
            time.sleep(1)
    if destination["encrypt"]:
        path.unlink(missing_ok=True)


def alert(text):
    """Best effort, and never raises: an alert that fails is written on its destination."""
    for destination in db.rows("SELECT * FROM destinations WHERE enabled = 1 AND alerts = 1"):
        try:
            bot_for(destination).message(destination["chat_id"], text)
        except (SendError, RuntimeError) as error:
            db.update("destinations", destination["id"], last_error=str(error))
