<p align="center">
  <img src="./assets/readme/banner.svg" width="100%" alt="Backup Hub: every VPN panel backed up in one hub, encrypted, with a copy in Bale and Telegram">
</p>

<h1 align="center">Backup Hub</h1>

<p align="center">Scheduled, checked and encrypted backups for VPN panels, kept on your own server with a copy in Bale or Telegram.</p>

<p align="center"><a href="README.md">فارسی</a> · <b>English</b></p>

Backup Hub runs on a server apart from your panels. It collects a backup from each one, checks the file, keeps it, and sends an encrypted copy to a chat. It tells you when a server falls behind.

- **Any interval from one minute to a week,** per server. Unchanged data is not stored twice.
- **Finds the panel by itself:** its version, its database and its files.
- **Consistent copies** of SQLite, MySQL / MariaDB and PostgreSQL, with checksums and a database check before a backup is accepted.
- **Bale and Telegram** with AES-256, 45 MB parts and resumed uploads.
- **Retention** by last, daily and weekly copies, and pinned backups.
- **Persian web panel,** right to left, light and dark, built with [Nasim](https://nasim.nyxon.tech/).

## Panels

3x-ui (old and new), x-ui forks, TX-UI, PasarGuard (old and new), Marzban, Marzneshin, Rebecca, Remnawave, Hiddify, S-UI, Xboard, IBSng, Blitz, WGDashboard, wg-easy, AmneziaWG, Outline, OpenVPN, OpenVPN Access Server, SoftEther, and any paths you name.

## Install

On Ubuntu 22.04, Debian 12 or newer:

```bash
curl -fsSL https://raw.githubusercontent.com/Emadhabibnia1385/Backup-Hub/main/install-hub.sh -o install-hub.sh && sudo bash install-hub.sh
```

No domain is needed: the hub makes its own certificate and agents check its fingerprint. Keep a copy of `/var/lib/backup-hub/secret.key` elsewhere.

Servers are added from the web panel in one of three ways: an **agent** (one command, no open port), **SSH** (nothing installed), or the **panel's API** (x-ui family and S-UI).

## Open a backup without the hub

```bash
cat FILE.tar.gz.enc.part* > FILE.tar.gz.enc   # only if it came in parts
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 -in FILE.tar.gz.enc -out FILE.tar.gz
```

Restore steps for each panel are on the server's page. Try one on a spare server before you need it.

Design review guided by [unslop](https://github.com/heydamir/unslop) by Damir Sokolovsky.

[Changelog](CHANGELOG.md) · [Security](SECURITY.md) · [MIT license](LICENSE)
