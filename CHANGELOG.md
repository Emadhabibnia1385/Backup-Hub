# Changelog

**English** · [فارسی](CHANGELOG.fa.md)

## 2.0.0

A full rewrite of the Iran panel backuper under its new name, **Backup Hub**.

### New

- 18 kinds of panel instead of x-ui alone, with the panel and its version found automatically, and custom paths for everything else.
- Three ways to connect: agent, SSH and the panel's API.
- Backup intervals from 1 minute to a week, set per server.
- Encrypted delivery to Bale and Telegram in parts, with resumed uploads and proxy support.
- A new web panel built with Nasim: dashboard, servers, backups, destinations and settings.
- The web panel, its errors and its alerts in English and Persian, switched with one button.
- A strip of the last 14 days beside every server, and a dashboard chart of good and failed backups.
- Daily and weekly retention, pinned backups, and a restore guide for each panel.
- Alerts for late backups, repeated errors and low disk space.
- A one-line installer with updates that roll back, and migration from the old version.

### Security

- HTTPS by default with certificate fingerprint checks, single-use install codes and encrypted storage of credentials.
- Every backup is checked with a checksum and the database's own check before it is accepted.

### Fixed

- The bot token's name in `.env.example` now matches what `bot.py` reads (`TOKEN`).
