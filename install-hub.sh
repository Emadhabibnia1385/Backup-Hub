#!/usr/bin/env bash
# Backup Hub: install, update and manage the central server (Debian, Ubuntu).
#   sudo bash install-hub.sh            menu
#   sudo bash install-hub.sh install | update | password | migrate | status | logs | uninstall
# Settings for a server with limited internet: PIP_INDEX_URL, HUB_REPO, HUB_BRANCH, or HUB_SOURCE=/path/to/a/copy
set -euo pipefail

REPO="${HUB_REPO:-https://github.com/Emadhabibnia1385/Backup-Hub.git}"
BRANCH="${HUB_BRANCH:-main}"
APP=/opt/backup-hub
DATA=/var/lib/backup-hub
UNIT=/etc/systemd/system/backup-hub.service
OLD=/root/backup-hub
USER_NAME=backuphub

say()  { printf '\033[36m➜\033[0m %s\n' "$*"; }
good() { printf '\033[32m✓\033[0m %s\n' "$*"; }
die()  { printf '\033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }
ask()  { local answer; read -rp "  $1 [$2]: " answer </dev/tty; printf '%s' "${answer:-$2}"; }
hub()  { (cd "$APP/src" && runuser -u "$USER_NAME" -- env HUB_DATA="$DATA" ${HUB_ADMIN_PASSWORD:+HUB_ADMIN_PASSWORD="$HUB_ADMIN_PASSWORD"} "$APP/venv/bin/python" -m hub "$@"); }

[ "$(id -u)" -eq 0 ] || die "run this as root"

packages() {
  say "installing system packages"
  apt-get update -qq
  apt-get install -y -qq git python3 python3-venv ca-certificates curl >/dev/null
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' || die "python 3.10 or newer is needed (Ubuntu 22.04, Debian 12)"
}

fetch() {
  say "getting the program"
  install -d -m 755 "$APP"
  rm -rf "$APP/src.new"
  if [ -n "${HUB_SOURCE:-}" ]; then
    install -d "$APP/src.new"
    cp -r "$HUB_SOURCE/hub" "$APP/src.new/"
    cp "$HUB_SOURCE/install-hub.sh" "$APP/src.new/"
  else
    git clone -q --depth 1 --branch "$BRANCH" "$REPO" "$APP/src.new"
  fi
  [ -f "$APP/src.new/hub/static/index.html" ] || die "the web panel is missing from this copy"
  [ -d "$APP/venv" ] || python3 -m venv "$APP/venv"
  "$APP/venv/bin/pip" install -q --disable-pip-version-check -r "$APP/src.new/hub/requirements.txt"
  # The running copy is replaced only after everything above has worked.
  rm -rf "$APP/src.old"
  [ ! -d "$APP/src" ] || mv "$APP/src" "$APP/src.old"
  mv "$APP/src.new" "$APP/src"
  chmod -R a+rX "$APP"
}

unit() {
  cat > "$UNIT" <<EOF
[Unit]
Description=Backup Hub
After=network-online.target
Wants=network-online.target

[Service]
User=$USER_NAME
WorkingDirectory=$APP/src
Environment=HUB_DATA=$DATA PYTHONUNBUFFERED=1
ExecStart=$APP/venv/bin/python -m hub serve
Restart=always
RestartSec=3
UMask=0077
AmbientCapabilities=CAP_NET_BIND_SERVICE
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=$DATA

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable backup-hub >/dev/null 2>&1
}

restart() {
  systemctl restart backup-hub
  sleep 3
  systemctl is-active --quiet backup-hub || die "the service did not start: journalctl -u backup-hub -n 50"
}

install_hub() {
  [ ! -f "$DATA/hub.json" ] || die "already installed; use update"
  packages
  id "$USER_NAME" >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin "$USER_NAME"
  install -d -m 700 -o "$USER_NAME" -g "$USER_NAME" "$DATA"

  local port tls cert="" key="" host=0.0.0.0 legacy=0 name
  echo
  echo "  HTTPS:"
  echo "    1) own certificate, made now (no domain needed; agents check its fingerprint)"
  echo "    2) certificate files that you have"
  echo "    3) none: nginx or Caddy on this server does it"
  case "$(ask 'choose' 1)" in
    2) tls=files; cert="$(ask 'certificate (fullchain.pem)' /etc/backup-hub/fullchain.pem)"; key="$(ask 'key' /etc/backup-hub/privkey.pem)"
       runuser -u "$USER_NAME" -- test -r "$cert" && runuser -u "$USER_NAME" -- test -r "$key" \
         || die "user $USER_NAME cannot read these files" ;;
    3) tls=none; host=127.0.0.1 ;;
    *) tls=self ;;
  esac
  port="$(ask 'port of the web panel' 8443)"
  name="$(ask 'user name' admin)"

  if [ -f "$OLD/data/config.json" ]; then
    legacy="$(sed -n 's/^PORT *= *\([0-9]*\).*/\1/p' "$OLD/backup_hub.py" 2>/dev/null | head -1)"
    legacy="${legacy:-8080}"
    say "the old version was found; its clients can go on sending to port $legacy until you replace them"
  fi
  fetch
  hub init --username "$name" --host "$host" --port "$port" --tls "$tls" --cert "$cert" --key "$key" --legacy-port "$legacy" </dev/tty
  unit
  if [ "$legacy" != 0 ]; then migrate; else restart; fi
  echo
  good "Backup Hub is running"
  if [ "$tls" = none ]; then echo "  Point your web server at http://127.0.0.1:$port"
  else echo "  https://$(hostname -I | awk '{print $1}'):$port"; fi
  [ "$tls" != self ] || echo "  The browser warns once about the certificate, because no company signed it."
  echo "  Keep a copy of $DATA/secret.key somewhere else: without it the stored logins cannot be read."
}

migrate() {
  [ -f "$OLD/data/config.json" ] || die "no old version in $OLD"
  local copy
  copy="$(mktemp -d "$DATA/old.XXXXXX")"
  cp -r "$OLD/data" "$copy/"
  chown -R "$USER_NAME:$USER_NAME" "$copy"
  say "taking over servers and backups"
  hub migrate --from "$copy"
  rm -rf "$copy"
  systemctl disable --now backup-hub >/dev/null 2>&1 || true
  unit
  restart
  good "the old data is still in $OLD"
}

update_hub() {
  [ -f "$DATA/hub.json" ] || die "not installed"
  packages
  fetch
  unit
  systemctl restart backup-hub
  sleep 3
  if ! systemctl is-active --quiet backup-hub; then
    rm -rf "$APP/src" && mv "$APP/src.old" "$APP/src"
    systemctl restart backup-hub
    die "the new version did not start; the previous one is back. See: journalctl -u backup-hub -n 50"
  fi
  good "updated"
}

uninstall_hub() {
  local answer
  read -rp "  Remove the program? Backups stay in $DATA. Type yes: " answer </dev/tty
  [ "$answer" = yes ] || { say "nothing was changed"; return; }
  systemctl disable --now backup-hub >/dev/null 2>&1 || true
  rm -f "$UNIT"
  systemctl daemon-reload
  rm -rf "$APP"
  good "removed. The backups are still in $DATA"
}

run() {
  case "$1" in
    install)   install_hub ;;
    update)    update_hub ;;
    password)  hub password --username "$(ask 'user name' admin)" </dev/tty; good "changed; every open session was closed" ;;
    migrate)   migrate ;;
    status)    systemctl status backup-hub --no-pager -l || true ;;
    logs)      journalctl -u backup-hub -n 100 -f ;;
    uninstall) uninstall_hub ;;
    *) die "unknown command: $1" ;;
  esac
}

if [ $# -gt 0 ]; then run "$1"; exit; fi
printf '\n  \033[1mBackup Hub\033[0m\n\n  1) install\n  2) update\n  3) change password\n  4) take over the old version\n  5) status\n  6) logs\n  7) uninstall\n  0) exit\n\n'
case "$(ask 'choose' 0)" in
  1) run install ;; 2) run update ;; 3) run password ;; 4) run migrate ;;
  5) run status ;; 6) run logs ;; 7) run uninstall ;; *) exit 0 ;;
esac
