"""What the web panel says about each VPN panel. Where the data lives is in agent.PANELS."""
import re

from . import agent
from .words import say

XUI_NAMES = {"3x-ui": "3x-ui (ثنایی)", "alireza-x-ui": "x-ui (علیرضا)", "tx-ui": "TX-UI", "x-panel": "X-Panel",
             "x-ui": "x-ui (قدیمی)", "": "3x-ui / x-ui"}
NAMES = {"xui": "ثنایی و خانواده x-ui", "pasarguard": "پاسارگاد", "marzban": "مرزبان", "marzneshin": "مرزنشین",
         "rebecca": "ربکا", "remnawave": "رمناویو", "hiddify": "هیدیفای", "sui": "S-UI", "xboard": "Xboard",
         "ibsng": "IBSng", "blitz": "Blitz", "wgdashboard": "WGDashboard", "wgeasy": "wg-easy",
         "amneziawg": "AmneziaWG", "outline": "Outline", "openvpn": "OpenVPN", "openvpnas": "OpenVPN Access Server",
         "softether": "SoftEther", "custom": "مسیر دلخواه"}

# The first major version of the generation that changed the login, the schema or the way to restore.
NEW_SINCE = {"3x-ui": 3, "pasarguard": 5, "remnawave": 3}

COMPOSE_STEPS = [
    "روی سرور مقصد همان نسخه‌ی پنل را نصب کن (نسخه در manifest.json نوشته شده).",
    "{cli} down",
    "پوشه‌ی files آرشیو را سر جای خودش برگردان؛ فایل ‎.env حتماً باید همان فایل قبلی باشد.",
    "SQLite: فایل db/db.sqlite3 را جای دیتابیس پنل بگذار و فایل‌های ‎-wal و ‎-shm کنارش را پاک کن.",
    "MySQL / MariaDB: فقط کانتینر دیتابیس را روشن کن و db/db.sql را داخلش import کن.",
    "PostgreSQL / TimescaleDB: فقط کانتینر دیتابیس را روشن کن و با pg_restore --clean --if-exists فایل db/db.dump را برگردان.",
    "{cli} up، بعد تعداد کاربرها، یک لینک اشتراک و یک اتصال واقعی را چک کن.",
]
RESTORE = {
    "xui": ["روی سرور مقصد همان نسخه‌ی پنل را نصب کن.", "systemctl stop x-ui",
            "فایل db/x-ui.db را در ‎/etc/x-ui/x-ui.db بگذار (دسترسی 600) و فایل‌های ‎-wal و ‎-shm کنارش را پاک کن.",
            "اگر فایل db/x-ui.dump داری، پنل روی PostgreSQL بوده؛ آن را با pg_restore برگردان.",
            "گواهی‌ها را از files/root/cert برگردان.", "systemctl start x-ui",
            "ورود، تعداد اینباندها و یک اتصال واقعی را چک کن."],
    "sui": ["systemctl stop s-ui", "فایل db/s-ui.db را در ‎/usr/local/s-ui/db/s-ui.db بگذار (دسترسی 600).",
            "فایل‌های ‎-wal و ‎-shm کنارش را پاک کن.", "systemctl start s-ui"],
    "hiddify": ["همان نسخه‌ی هیدیفای را نصب کن.", "در صفحه‌ی Backup پنل، فایل db/hiddify.json را بارگذاری کن.",
                "لینک مدیر ممکن است عوض شود؛ بعد از بازگردانی hiddify admin را اجرا کن."],
}
CLI = {"pasarguard": "pasarguard", "marzban": "marzban", "marzneshin": "marzneshin", "rebecca": "rebecca",
       "remnawave": "docker compose", "xboard": "docker compose"}
GENERIC = ["همان نسخه‌ی برنامه را نصب کن و سرویسش را متوقف کن.",
           "محتوای پوشه‌ی files را با همان مسیرها به ریشه‌ی سرور برگردان.",
           "اگر پوشه‌ی db وجود دارد، دیتابیس را هم سر جایش بگذار.", "سرویس را روشن کن و یک اتصال واقعی را تست کن."]

API_PANELS = {"xui", "sui"}


def generation(panel, flavour, version):
    since = NEW_SINCE.get(flavour if panel == "xui" else panel)
    major = re.match(r"v?(\d+)", version or "")
    if since is None or not major:
        return ""
    return say("نسخه جدید" if int(major.group(1)) >= since else "نسخه قدیم")


def title(panel, flavour=""):
    return say(XUI_NAMES.get(flavour, flavour) if panel == "xui" else NAMES.get(panel, panel))


def describe(panel, flavour="", version=""):
    return {"panel": panel, "title": title(panel, flavour), "version": version,
            "generation": generation(panel, flavour, version)}


def restore_steps(panel):
    if panel in CLI:
        return [say(step).format(cli=CLI[panel]) for step in COMPOSE_STEPS]
    return [say(step) for step in RESTORE.get(panel, GENERIC)]


def catalog():
    return [{"id": panel, "title": title(panel) if panel != "xui" else say(NAMES[panel]), "api": panel in API_PANELS} for panel in agent.PANELS]
