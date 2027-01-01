<p align="center">
  <img src="./assets/readme/banner.svg" width="100%" alt="Backup Hub: every VPN panel backed up in one hub, encrypted, with a copy in Bale and Telegram">
</p>

<h1 align="center">Backup Hub</h1>

<p align="center">
  Backups of all your VPN panels in one place:<br>
  by the minute, checked, encrypted, with a copy in Bale or Telegram.
</p>

<p align="center">
  <a href="#install">Install</a> · <a href="#panels">Supported panels</a> · <a href="#bale">Connect Bale</a> · <a href="#restore">Restore</a> · <a href="#upgrade">Upgrade from the old version</a> · <a href="#faq">Troubleshooting</a>
</p>

<p align="center">
  <a href="https://github.com/Emadhabibnia1385/Backup-Hub/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/Emadhabibnia1385/Backup-Hub/tests.yml?branch=main&style=flat-square&color=0f766e&labelColor=134e4a&label=tests" alt="Tests"></a>
  <img src="https://img.shields.io/badge/version-2.0.0-0f766e?style=flat-square&labelColor=134e4a" alt="Version 2.0.0">
  <img src="https://img.shields.io/badge/python-3.10%2B-0f766e?style=flat-square&labelColor=134e4a" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/UI-Nasim-0f766e?style=flat-square&labelColor=134e4a" alt="Nasim UI">
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-MIT-0f766e?style=flat-square&labelColor=134e4a" alt="MIT license"></a>
</p>

<p align="center"><b>English</b> · <a href="README.fa.md">فارسی</a></p>

When a panel's server is lost, its users, keys and subscription links go with it. **Backup Hub** runs on a separate server, takes backups from all your panels, checks that every file is sound, and sends an encrypted copy to Bale or Telegram. If a server falls behind, it tells you.

<p align="center">
  <img src="./assets/readme/intro.gif" width="100%" alt="A 9-second tour of Backup Hub 2: the dashboard, supported panels, encrypted copies in Bale and Telegram, and the panel in Persian and English">
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="./assets/readme/dashboard-dark.jpg">
    <img src="./assets/readme/dashboard.jpg" width="100%" alt="The dashboard with server status, recent backups and a chart of good and failed backups over 14 days">
  </picture>
</p>
<p align="center"><sub>Screenshots use sample data. The web panel comes in English and Persian.</sub></p>

## What it does

| | |
| --- | --- |
| **Intervals by the minute** | Set per server, from 1 minute to a week. Unchanged data is not stored twice. |
| **Automatic detection** | Finds the panels on a server, their versions and their databases. |
| **Checked backups** | Live databases are copied with their own tools. SHA-256 and database integrity are checked before a backup is stored. |
| **Bale and Telegram** | Files are sent encrypted, large files go in parts, and an interrupted upload resumes from the same part. |
| **Retention** | Keeps the latest backups, one per day and one per week. Important ones can be pinned. |
| **Alerts** | Late backups, repeated errors and a filling disk, and a message once things recover. |
| **Web panel in English and Persian** | One button switches the language, and alerts in Bale and Telegram follow it. Light and dark, works on phones; built with [Nasim](https://nasim.nyxon.tech/). |

<a id="install"></a>

## Install

On a server **apart from your panels**, with Ubuntu 22.04, Debian 12 or newer:

```bash
curl -fsSL https://raw.githubusercontent.com/Emadhabibnia1385/Backup-Hub/main/install-hub.sh -o install-hub.sh && sudo bash install-hub.sh
```

Choose `install` from the menu. The installer asks for the kind of HTTPS, the port (`8443` by default) and the admin password, then shows the panel's address. No domain is needed.

> [!IMPORTANT]
> After installing, keep a copy of `/var/lib/backup-hub/secret.key` somewhere else. Without it, the passwords and tokens stored in the hub cannot be read.

## Add a server

<img src="./assets/readme/servers.jpg" width="100%" alt="The list of servers with status, the last 14 days, panel, version and backup interval">

Press **Add server** in the web panel and pick one of three ways:

| Way | Good for | What is installed on the server? |
| --- | --- | --- |
| **Agent** (recommended) | All panels, servers behind a firewall or NAT | A small service. It connects to the hub itself and opens no port. |
| **SSH** | All panels, when you want nothing installed | Nothing |
| **Panel API** | The x-ui family and S-UI, when you have no access to the server | Nothing |

For the agent, the web panel gives you a single-use command. Run it on the server and the same page shows the first backup arriving.

<a id="panels"></a>

## Supported panels

| Family | Panels |
| --- | --- |
| **x-ui** | 3x-ui (Sanaei) old and new, Alireza's x-ui, TX-UI and the older x-ui |
| **Marzban and relatives** | Marzban, Marzneshin, PasarGuard old and new, Rebecca |
| **Full management** | Hiddify, Remnawave, S-UI, Xboard, IBSng, Blitz |
| **WireGuard and others** | WGDashboard, wg-easy, AmneziaWG, Outline, OpenVPN, OpenVPN Access Server, SoftEther |
| **Anything else** | Custom paths: any file or folder you name |

SQLite, MySQL / MariaDB and PostgreSQL / TimescaleDB are covered, and so are Docker installs.

<a id="bale"></a>

## Connect Bale or Telegram

<img src="./assets/readme/destinations-dark.jpg" width="100%" alt="Settings of a Bale destination: encryption, discreet text and failure alerts">

1. Make a bot with `@botfather` in Bale and copy its token.
2. Add the bot to your backup group and write a message there.
3. Enter the token under **Destinations**. The hub finds the chats; pick one.

Files are encrypted with AES-256 and a password you choose. **Write that password down somewhere outside the server.** Inside Iran the hub reaches Bale directly; for Telegram you can set a proxy.

<a id="restore"></a>

## Restore

A file downloaded from the web panel is not encrypted. A file from Bale or Telegram opens on any Linux machine, without the hub:

```bash
# only if it came in parts
cat FILE.tar.gz.enc.part* > FILE.tar.gz.enc

# decrypt
openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -md sha256 -in FILE.tar.gz.enc -out FILE.tar.gz
tar -xzf FILE.tar.gz
```

The archive holds `manifest.json` (the panel's version and checksums), a `db` folder and a `files` folder. The steps for each panel are on its server's page, in the **Restore** tab. **Try it once on a spare server before you need it.**

<a id="upgrade"></a>

## Upgrade from the old version

Run the installer on the same master server. It finds the previous version in `/root/backup-hub` and moves its servers and backups over; the old folder is left untouched. Old clients keep working until you replace each one with the new agent from its server's page.

## Commands

```bash
sudo bash install-hub.sh update      # update; goes back to the previous version if it does not start
sudo bash install-hub.sh password    # a new admin password
sudo bash install-hub.sh status      # the service's status
sudo bash install-hub.sh logs        # live log
sudo bash install-hub.sh uninstall   # remove the program; backups stay
```

## Security

- The agent's connection uses HTTPS and checks the certificate's fingerprint, even without a domain.
- The install code works once and for one hour. Only a hash of the agent's token is stored.
- SSH and panel passwords are stored encrypted, and the web panel never shows them.
- Sign-in attempts are limited, and the service runs as its own user without root access.
- With discreet text on, panel names and user counts stay out of Bale messages and file names.

Report a security problem privately: [SECURITY.md](SECURITY.md)

<a id="faq"></a>

## Troubleshooting

<details>
<summary><b>The browser says the certificate is not valid</b></summary>

Without a domain the hub makes its own certificate, so this message is expected. If you have a domain, choose option 2 (certificate files) or 3 (nginx or Caddy) while installing.
</details>

<details>
<summary><b>The server does not connect after running the command</b></summary>

Read the log on the panel's server and make sure it can reach the hub's port:

```bash
journalctl -u backup-hub-agent -n 50 --no-pager
```

The install code expires after an hour; get a new command from the server's page.
</details>

<details>
<summary><b>The hub does not find the Bale chat</b></summary>

The bot must be a member of the group, and a message must be written after it joined. Then search for chats again, or enter the chat id by hand.
</details>

<details>
<summary><b>The server cannot reach GitHub or PyPI</b></summary>

Copy the project to the server and give it a pip mirror:

```bash
sudo HUB_SOURCE=/root/Backup-Hub PIP_INDEX_URL=https://mirror.example/simple bash install-hub.sh install
```
</details>

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r hub/requirements.txt pytest
python -m pytest                              # tests
cd web && npm ci && npm run build             # output in hub/static
```

| Folder | Contents |
| --- | --- |
| `hub/` | The server, schedule, delivery, and `agent.py`, which runs on the panels |
| `web/` | The web panel, with React and [Nasim](https://nasim.nyxon.tech/) |
| `tests/` | Tests of the agent, the hub and the whole path |
| `bot.py` | The earlier port-merging bot; [its guide](docs/merge-bot.md) (Persian) |

Changes in each version are in [CHANGELOG.md](CHANGELOG.md).

## Support

Questions and problems: [Issues](https://github.com/Emadhabibnia1385/Backup-Hub/issues) or Telegram [@EmadHabibnia](https://t.me/EmadHabibnia)

Panel knowledge from [VPNOpsNyx](https://github.com/nyxon-tech/vpnopsnyx), interface built with [Nasim](https://nasim.nyxon.tech/). Design review guided by [unslop](https://github.com/heydamir/unslop) by Damir Sokolovsky. Released under the [MIT license](LICENSE).
