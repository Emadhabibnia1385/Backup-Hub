"""English for what the hub says. The code holds the Persian text, and so does the database, so an error
that was stored before a change of language still reads right after it."""
import re
from contextvars import ContextVar

from . import db

LANGUAGES = ("en", "fa")
_asked = ContextVar("language", default=None)

EN = {
    # the web panel's API
    "درخواست نامعتبر": "Invalid request",
    "حجم درخواست زیاد است": "The request is too large",
    "تلاش ناموفق زیاد بود؛ چند دقیقه دیگر دوباره امتحان کن": "Too many failed attempts; try again in a few minutes",
    "دوباره وارد شو": "Sign in again",
    "نام کاربری یا رمز درست نیست": "The username or password is wrong",
    "رمز فعلی درست نیست": "The current password is wrong",
    "این سرور پیدا نشد": "This server was not found",
    "این پنل پشتیبانی نمی‌شود": "This panel is not supported",
    "حداقل یک مسیر بنویس": "Enter at least one path",
    "آدرس را بنویس": "Enter the address",
    "روش API فقط برای خانواده x-ui و S-UI است": "The API way is only for the x-ui family and S-UI",
    "توکن API یا نام کاربری و رمز پنل لازم است": "An API token, or the panel's username and password, is needed",
    "رمز یا کلید خصوصی SSH لازم است": "An SSH password or private key is needed",
    "این سرور متوقف است؛ اول فعالش کن": "This server is paused; resume it first",
    "کلاینت قدیمی فقط سر زمان خودش بکاپ می‌فرستد؛ ایجنت جدید را نصب کن":
        "The old client sends backups only on its own schedule; install the new agent",
    "ایجنت هنوز روی سرور نصب نشده است": "The agent is not installed on the server yet",
    "یک بکاپ همین حالا در حال انجام است": "A backup is already running",
    "این سرور به ایجنت نیاز ندارد": "This server does not need an agent",
    "این بکاپ پیدا نشد": "This backup was not found",
    "فایل این بکاپ روی دیسک نیست": "This backup's file is not on the disk",
    "این بکاپ دیتابیس جدا ندارد": "This backup has no separate database",
    "فایل روی دیسک با نسخه‌ی اول فرق دارد": "the file on the disk differs from the original",
    "بکاپ سالم نیست: ": "The backup is not sound: ",
    "این مقصد پیدا نشد": "This destination was not found",
    "این مقصد غیرفعال است": "This destination is off",
    "پروکسی باید مثل socks5://127.0.0.1:1080 باشد": "The proxy must look like socks5://127.0.0.1:1080",
    "رمز آرشیو حداقل ۱۰ حرف است": "The archive password needs at least 10 characters",
    "برای ارسال رمزدار، رمز آرشیو را تعیین کن": "Set the archive password to send encrypted files",
    "پیام آزمایشی نرسید: ": "The test message did not arrive: ",
    "توکن ربات درست نیست": "The bot token is wrong",
    "اول رمز آرشیو را در تنظیمات تعیین کن": "Set the archive password in the settings first",
    "آدرس باید مثل https://backup.example.com باشد": "The address must look like https://backup.example.com",
    "پیدا نشد": "Not found",
    # runs
    "ایجنت وسط بکاپ قطع شد": "The agent lost its connection during the backup",
    "سرور هیچ بکاپی نفرستاد": "The server sent no backup",
    "بکاپ نیمه‌کاره ماند": "The backup did not finish",
    "هاب وسط بکاپ دوباره راه‌اندازی شد": "The hub restarted during the backup",
    "خطای داخلی: ": "Internal error: ",
    "کلید SSH سرور عوض شده است. اگر سرور را دوباره نصب کرده‌ای، کلید ذخیره‌شده را پاک کن":
        "The server's SSH key has changed. If you reinstalled the server, forget the stored key",
    "نام کاربری، رمز یا کلید SSH درست نیست": "The SSH username, password or key is wrong",
    "اتصال SSH برقرار نشد: ": "Could not connect over SSH: ",
    "کلید خصوصی SSH خوانده نشد": "The SSH private key could not be read",
    "اجرای دستور روی سرور ناموفق بود: ": "The command failed on the server: ",
    "بدون پیام": "no message",
    "کاربر SSH باید root باشد یا sudo بدون رمز داشته باشد": "The SSH user must be root or have sudo without a password",
    "روی سرور python3 نصب نیست": "python3 is not installed on the server",
    "ارتباط SSH وسط کار قطع شد: ": "The SSH connection was lost: ",
    "آدرس پنل درست نیست؛ مسیر مخفی (web base path) را هم در آدرس بنویس":
        "The panel's address is wrong; include its secret path (web base path)",
    "پنل نام کاربری یا رمز را قبول نکرد": "The panel refused the username or password",
    "S-UI دیتابیس را نداد؛ آدرس و توکن API را بررسی کن": "S-UI did not give its database; check the address and the API token",
    "پنل دیتابیس را نداد؛ آدرس، توکن و سطح دسترسی آن را بررسی کن":
        "The panel did not give its database; check the address, the token and what the token may do",
    "گواهی TLS پنل معتبر نیست. اگر گواهی خودامضا داری، گزینه‌اش را روشن کن":
        "The panel's TLS certificate is not valid. If it is self-signed, turn that option on",
    "پنل جواب نداد: ": "The panel did not answer: ",
    # Bale and Telegram
    "پیام‌رسان جواب نداد: ": "The messenger did not answer: ",
    "محدودیت تعداد ارسال": "Too many messages were sent",
    "رمز آرشیو در تنظیمات تعیین نشده است": "The archive password is not set in the settings",
    "این بکاپ دیگر روی هاب نیست": "This backup is no longer on the hub",
    "✅ این گفتگو برای دریافت بکاپ‌ها وصل شد": "✅ This chat is now connected and will receive backups",
    "✅ پیام آزمایشی بکاپ هاب": "✅ Test message from Backup Hub",
    "کاربر": "users", "کلاینت": "clients", "اینباند": "inbounds",
    "🔒 رمزدار": "🔒 Encrypted",
    "🧩 بخش {part} از {parts}": "🧩 Part {part} of {parts}",
    "هنوز هیچ": "none yet",
    "⚠️ بکاپ «{name}» انجام نمی‌شود.\nآخرین بکاپ سالم: {when}": "⚠️ Backups of “{name}” are failing.\nLast good backup: {when}",
    "✅ بکاپ «{name}» دوباره انجام می‌شود": "✅ Backups of “{name}” are working again",
    "⚠️ فضای بکاپ هاب رو به پایان است: {free} باقی مانده": "⚠️ Backup Hub is running out of space: {free} left",
    # panels
    "3x-ui (ثنایی)": "3x-ui (Sanaei)", "x-ui (علیرضا)": "x-ui (Alireza)", "x-ui (قدیمی)": "x-ui (older)",
    "ثنایی و خانواده x-ui": "3x-ui and the x-ui family", "پاسارگاد": "PasarGuard", "مرزبان": "Marzban",
    "مرزنشین": "Marzneshin", "ربکا": "Rebecca", "رمناویو": "Remnawave", "هیدیفای": "Hiddify", "مسیر دلخواه": "Custom paths",
    "نسخه جدید": "New version", "نسخه قدیم": "Old version",
    # restore guides
    "روی سرور مقصد همان نسخه‌ی پنل را نصب کن (نسخه در manifest.json نوشته شده)":
        "Install the same version of the panel on the target server (manifest.json names it)",
    "پوشه‌ی files آرشیو را سر جای خودش برگردان؛ فایل ‎.env حتماً باید همان فایل قبلی باشد":
        "Put the archive's files folder back in its place; the .env file must be the original one",
    "SQLite: فایل db/db.sqlite3 را جای دیتابیس پنل بگذار و فایل‌های ‎-wal و ‎-shm کنارش را پاک کن":
        "SQLite: put db/db.sqlite3 in place of the panel's database and delete the -wal and -shm files beside it",
    "MySQL / MariaDB: فقط کانتینر دیتابیس را روشن کن و db/db.sql را داخلش import کن":
        "MySQL / MariaDB: start only the database container and import db/db.sql into it",
    "PostgreSQL / TimescaleDB: فقط کانتینر دیتابیس را روشن کن و با pg_restore --clean --if-exists فایل db/db.dump را برگردان":
        "PostgreSQL / TimescaleDB: start only the database container and restore db/db.dump with pg_restore --clean --if-exists",
    "{cli} up، بعد تعداد کاربرها، یک لینک اشتراک و یک اتصال واقعی را چک کن":
        "{cli} up, then check the number of users, a subscription link and a real connection",
    "روی سرور مقصد همان نسخه‌ی پنل را نصب کن": "Install the same version of the panel on the target server",
    "فایل db/x-ui.db را در ‎/etc/x-ui/x-ui.db بگذار (دسترسی 600) و فایل‌های ‎-wal و ‎-shm کنارش را پاک کن":
        "Put db/x-ui.db at /etc/x-ui/x-ui.db (mode 600) and delete the -wal and -shm files beside it",
    "اگر فایل db/x-ui.dump داری، پنل روی PostgreSQL بوده؛ آن را با pg_restore برگردان":
        "If there is a db/x-ui.dump, the panel ran on PostgreSQL; restore it with pg_restore",
    "گواهی‌ها را از files/root/cert برگردان": "Put the certificates back from files/root/cert",
    "ورود، تعداد اینباندها و یک اتصال واقعی را چک کن": "Check the login, the number of inbounds and a real connection",
    "فایل db/s-ui.db را در ‎/usr/local/s-ui/db/s-ui.db بگذار (دسترسی 600)":
        "Put db/s-ui.db at /usr/local/s-ui/db/s-ui.db (mode 600)",
    "فایل‌های ‎-wal و ‎-shm کنارش را پاک کن": "Delete the -wal and -shm files beside it",
    "همان نسخه‌ی هیدیفای را نصب کن": "Install the same version of Hiddify",
    "در صفحه‌ی Backup پنل، فایل db/hiddify.json را بارگذاری کن": "Upload db/hiddify.json on the panel's Backup page",
    "لینک مدیر ممکن است عوض شود؛ بعد از بازگردانی hiddify admin را اجرا کن":
        "The admin link may change; run hiddify admin after the restore",
    "همان نسخه‌ی برنامه را نصب کن و سرویسش را متوقف کن": "Install the same version of the program and stop its service",
    "محتوای پوشه‌ی files را با همان مسیرها به ریشه‌ی سرور برگردان":
        "Copy the contents of the files folder back to the server's root, on the same paths",
    "اگر پوشه‌ی db وجود دارد، دیتابیس را هم سر جایش بگذار": "If there is a db folder, put the database back in its place too",
    "سرویس را روشن کن و یک اتصال واقعی را تست کن": "Start the service and test a real connection",
}
PREFIXES = [text for text in EN if text.endswith(": ")]


def ask(header):
    """The language one request wants; work outside a request uses the hub's own."""
    _asked.set(header if header in LANGUAGES else None)


def asked():
    return _asked.get()


def language():
    return _asked.get() or db.setting("language")


def say(text):
    """The text in the language in use. What has no translation, such as a server's own message, stays as it is."""
    if not text or language() == "fa" or not re.search("[\u0600-\u06ff]", text):
        return text
    found = EN.get(text.removesuffix("."))
    if found:
        return found
    for prefix in PREFIXES:
        if text.startswith(prefix):
            return EN[prefix] + say(text[len(prefix):])
    return text
