<p align="center">
  <img src="./assets/readme/banner.svg" width="100%" alt="Backup Hub: بکاپ همه‌ی پنل‌های VPN در یک هاب، رمزدار و با ارسال به بله و تلگرام">
</p>

<h1 align="center">بکاپ هاب</h1>

<p align="center">
  بکاپ همه‌ی پنل‌های VPN در یک جا:<br>
  با فاصله‌ی دقیقه‌ای، بررسی‌شده، رمزدار، و با یک نسخه در بله و تلگرام.
</p>

<p align="center">
  <a href="#install">نصب</a> · <a href="#panels">پنل‌های پشتیبانی‌شده</a> · <a href="#bale">اتصال بله</a> · <a href="#restore">بازگردانی</a> · <a href="#upgrade">ارتقا از نسخه‌ی قدیمی</a> · <a href="#faq">رفع مشکل</a>
</p>

<p align="center">
  <a href="https://github.com/Emadhabibnia1385/Backup-Hub/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/Emadhabibnia1385/Backup-Hub/tests.yml?branch=main&style=flat-square&color=0f766e&labelColor=134e4a&label=tests" alt="Tests"></a>
  <img src="https://img.shields.io/badge/version-2.0.0-0f766e?style=flat-square&labelColor=134e4a" alt="Version 2.0.0">
  <img src="https://img.shields.io/badge/python-3.10%2B-0f766e?style=flat-square&labelColor=134e4a" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/UI-Nasim-0f766e?style=flat-square&labelColor=134e4a" alt="Nasim UI">
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-MIT-0f766e?style=flat-square&labelColor=134e4a" alt="MIT license"></a>
</p>

<p align="center"><a href="README.md">English</a> · <b>فارسی</b></p>

سرور پنل که از دست برود، کاربرها، کلیدها و لینک‌های اشتراک هم با آن می‌روند. **بکاپ هاب** روی یک سرور جدا می‌نشیند، از همه‌ی پنل‌ها بکاپ می‌گیرد، سالم بودن هر فایل را بررسی می‌کند و یک نسخه‌ی رمزدار به بله یا تلگرام می‌فرستد. اگر بکاپ سروری عقب بیفتد، خودش خبر می‌دهد.

<p align="center">
  <img src="./assets/readme/intro.fa.gif" width="100%" alt="معرفی ۹ ثانیه‌ای بکاپ هاب ۲: داشبورد، پنل‌های پشتیبانی‌شده، ارسال رمزدار به بله و تلگرام، و پنل فارسی و انگلیسی">
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/readme/dashboard-dark.fa.jpg">
    <img src="./assets/readme/dashboard.fa.jpg" width="100%" alt="داشبورد بکاپ هاب با وضعیت سرورها، آخرین بکاپ‌ها و نمودار بکاپ‌های موفق و ناموفق ۱۴ روز">
  </picture>
</p>
<p align="center"><sub>تصویرها با داده‌ی نمونه گرفته شده‌اند.</sub></p>

## چه کار می‌کند

| | |
| --- | --- |
| **فاصله‌ی دقیقه‌ای** | برای هر سرور جدا، از ۱ دقیقه تا یک هفته. اگر چیزی عوض نشده باشد، نسخه‌ی تکراری ذخیره نمی‌شود. |
| **تشخیص خودکار** | پنل‌های روی سرور، نسخه و نوع دیتابیس را خودش پیدا می‌کند. |
| **بکاپ بررسی‌شده** | دیتابیس زنده با ابزار خودش کپی می‌شود و SHA-256 و سلامت دیتابیس پیش از ذخیره چک می‌شود. |
| **بله و تلگرام** | فایل‌ها رمزدار می‌روند، فایل بزرگ چندبخشی می‌شود و ارسال قطع‌شده از همان بخش ادامه پیدا می‌کند. |
| **نگهداری هوشمند** | آخرین‌ها، یکی برای هر روز و یکی برای هر هفته می‌ماند. بکاپ مهم را می‌شود سنجاق کرد. |
| **هشدار** | بکاپ عقب‌افتاده، خطای پشت سر هم و پر شدن دیسک، همراه خبر درست شدنش. |
| **پنل وب فارسی و انگلیسی** | زبان با یک دکمه عوض می‌شود و هشدارهای بله و تلگرام هم به همان زبان می‌آیند. روشن و تاریک، مناسب موبایل؛ ساخته‌شده با [نسیم](https://nasim.nyxon.tech/). |

<a id="install"></a>

## نصب

روی یک سرور **جدا از پنل‌ها** با Ubuntu 22.04 یا Debian 12 به بالا:

```bash
curl -fsSL https://raw.githubusercontent.com/Emadhabibnia1385/Backup-Hub/main/install-hub.sh -o install-hub.sh && sudo bash install-hub.sh
```

از منو `install` را بزن. نصب‌کننده نوع HTTPS، پورت (پیش‌فرض `8443`) و رمز مدیر را می‌پرسد و آدرس پنل را نشان می‌دهد. دامنه لازم نیست.

> [!IMPORTANT]
> بعد از نصب، یک کپی از `/var/lib/backup-hub/secret.key` را جای دیگری نگه دار. بدون آن، رمزها و توکن‌های ذخیره‌شده‌ی هاب خوانده نمی‌شوند.

## اضافه کردن سرور

<img src="./assets/readme/servers.fa.jpg" width="100%" alt="فهرست سرورها با وضعیت، نوار ۱۴ روز گذشته، پنل، نسخه و فاصله‌ی بکاپ">

در پنل وب «افزودن سرور» را بزن و یکی از سه راه را انتخاب کن:

| روش | مناسب برای | روی سرور چه نصب می‌شود؟ |
| --- | --- | --- |
| **ایجنت** (پیشنهادی) | همه‌ی پنل‌ها، سرور پشت فایروال یا NAT | یک سرویس کوچک. خودش به هاب وصل می‌شود و پورتی باز نمی‌کند. |
| **SSH** | همه‌ی پنل‌ها، وقتی نمی‌خواهی چیزی نصب شود | هیچ |
| **API پنل** | خانواده‌ی x-ui و S-UI، وقتی به سرور دسترسی نداری | هیچ |

برای ایجنت، پنل وب یک دستور یک‌بارمصرف می‌دهد. آن را روی سرور بزن و همان صفحه رسیدن اولین بکاپ را نشان می‌دهد.

<a id="panels"></a>

## پنل‌های پشتیبانی‌شده

| خانواده | پنل‌ها |
| --- | --- |
| **x-ui** | 3x-ui (ثنایی) قدیم و جدید، x-ui علیرضا، TX-UI و x-ui قدیمی |
| **مرزبان و هم‌خانواده‌ها** | مرزبان، مرزنشین، پاسارگاد قدیم و جدید، ربکا |
| **مدیریت کامل** | هیدیفای، Remnawave، S-UI، Xboard، IBSng، Blitz |
| **وایرگارد و بقیه** | WGDashboard، wg-easy، AmneziaWG، Outline، OpenVPN، OpenVPN Access Server، SoftEther |
| **هر چیز دیگر** | «مسیر دلخواه»: هر فایل و پوشه‌ای که بدهی |

دیتابیس‌های SQLite، MySQL / MariaDB و PostgreSQL / TimescaleDB، و نصب با Docker پوشش داده شده‌اند.

<a id="bale"></a>

## اتصال بله یا تلگرام

<img src="./assets/readme/destinations-dark.fa.jpg" width="100%" alt="تنظیمات مقصد بله: رمزگذاری، متن بی‌نشان و هشدار خرابی">

1. در بله از `@botfather` یک ربات بساز و توکنش را بردار.
2. ربات را به گروه بکاپ اضافه کن و آنجا یک پیام بنویس.
3. در بخش «بله و تلگرام» توکن را وارد کن. هاب گفتگوها را پیدا می‌کند؛ یکی را انتخاب کن.

فایل‌ها با AES-256 و رمزی که خودت تعیین می‌کنی بسته می‌شوند. **این رمز را جایی بیرون از سرور یادداشت کن.** هاب داخل ایران مستقیم به بله می‌رسد؛ برای تلگرام می‌شود پروکسی گذاشت.

<a id="restore"></a>

## بازگردانی

فایلی که از پنل وب دانلود می‌کنی رمز ندارد. برای فایلی که در بله یا تلگرام است، هاب لازم نیست و روی هر لینوکسی باز می‌شود:

```bash
# اگر فایل چندبخشی است
cat FILE.tar.gz.enc.part* > FILE.tar.gz.enc

# باز کردن رمز
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 -in FILE.tar.gz.enc -out FILE.tar.gz
tar -xzf FILE.tar.gz
```

داخل آرشیو `manifest.json` (نسخه‌ی پنل و checksumها)، پوشه‌ی `db` و پوشه‌ی `files` است. مراحل برگرداندن هر پنل در صفحه‌ی همان سرور، زبانه‌ی «بازگردانی» نوشته شده. **پیش از روز حادثه یک بار روی سرور آزمایشی امتحانش کن.**

<a id="upgrade"></a>

## ارتقا از نسخه‌ی قدیمی

نصب‌کننده را روی همان سرور مستر اجرا کن. نسخه‌ی قبلی را در `/root/backup-hub` پیدا می‌کند و سرورها و بکاپ‌ها را منتقل می‌کند؛ پوشه‌ی قبلی دست نمی‌خورد. کلاینت‌های قدیمی هم به کارشان ادامه می‌دهند تا با فرصت، از صفحه‌ی هر سرور «جایگزینی با ایجنت جدید» را بزنی.

## دستورها

```bash
sudo bash install-hub.sh update      # به‌روزرسانی؛ اگر بالا نیاید، نسخه‌ی قبل برمی‌گردد
sudo bash install-hub.sh password    # رمز تازه برای مدیر
sudo bash install-hub.sh status      # وضعیت سرویس
sudo bash install-hub.sh logs        # لاگ زنده
sudo bash install-hub.sh uninstall   # حذف برنامه؛ بکاپ‌ها می‌مانند
```

## امنیت

- اتصال ایجنت با HTTPS و اثر انگشت گواهی بررسی می‌شود، حتی بدون دامنه.
- کد نصب یک‌بارمصرف است و یک ساعت اعتبار دارد. توکن ایجنت فقط به‌صورت هش ذخیره می‌شود.
- رمزهای SSH و پنل رمزشده می‌مانند و پنل وب هیچ‌وقت نشانشان نمی‌دهد.
- ورود محدودیت تلاش دارد و سرویس با کاربر جدا و بدون دسترسی root اجرا می‌شود.
- با «متن بی‌نشان»، نام پنل و آمار کاربرها در پیام بله و نام فایل نمی‌آید.

گزارش خصوصی مشکل امنیتی: [SECURITY.fa.md](SECURITY.fa.md)

<a id="faq"></a>

## رفع مشکل

<details>
<summary><b>مرورگر می‌گوید گواهی معتبر نیست</b></summary>

در نصب بدون دامنه، گواهی را خود هاب می‌سازد و این پیام طبیعی است. اگر دامنه داری، هنگام نصب گزینه‌ی ۲ (فایل گواهی) یا ۳ (nginx یا Caddy) را انتخاب کن.
</details>

<details>
<summary><b>سرور بعد از زدن دستور وصل نمی‌شود</b></summary>

روی سرور پنل لاگ را ببین و مطمئن شو به پورت هاب دسترسی دارد:

```bash
journalctl -u backup-hub-agent -n 50 --no-pager
```

کد نصب بعد از یک ساعت باطل می‌شود؛ از صفحه‌ی سرور دستور تازه بگیر.
</details>

<details>
<summary><b>هاب گفتگوی بله را پیدا نمی‌کند</b></summary>

ربات باید عضو گروه باشد و بعد از عضویت یک پیام نوشته شده باشد. بعد دوباره «پیدا کردن گفتگوها» را بزن، یا شناسه‌ی گفتگو را دستی وارد کن.
</details>

<details>
<summary><b>سرور به GitHub یا PyPI دسترسی ندارد</b></summary>

پروژه را روی سرور کپی کن و آینه‌ی pip بده:

```bash
sudo HUB_SOURCE=/root/Backup-Hub PIP_INDEX_URL=https://mirror.example/simple bash install-hub.sh install
```
</details>

## توسعه

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r hub/requirements.txt pytest
python -m pytest                              # تست‌ها
cd web && npm ci && npm run build             # خروجی در hub/static
```

| پوشه | محتوا |
| --- | --- |
| `hub/` | سرور، زمان‌بندی، ارسال و `agent.py` که روی پنل‌ها اجرا می‌شود |
| `web/` | پنل وب با React و [نسیم](https://nasim.nyxon.tech/) |
| `tests/` | تست‌های ایجنت، هاب و مسیر کامل |
| `bot.py` | ربات قبلی ادغام پورت؛ [راهنمایش](docs/merge-bot.md) |

تغییرات هر نسخه در [CHANGELOG.fa.md](CHANGELOG.fa.md) است.

## پشتیبانی

سؤال و مشکل: [Issues](https://github.com/Emadhabibnia1385/Backup-Hub/issues) یا تلگرام [@EmadHabibnia](https://t.me/EmadHabibnia)

دانش پنل‌ها از [VPNOpsNyx](https://github.com/nyxon-tech/vpnopsnyx) و رابط کاربری با [نسیم](https://nasim.nyxon.tech/). بازبینی طراحی با راهنمای [unslop](https://github.com/heydamir/unslop) از Damir Sokolovsky. منتشرشده با مجوز [MIT](LICENSE).
