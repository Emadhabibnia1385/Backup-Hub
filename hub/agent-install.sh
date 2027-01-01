#!/usr/bin/env bash
# Installs the Backup Hub agent on a panel server. The command with its one-time code comes from the web panel.
#   install.sh --hub URL --code CODE [--pin SHA256]     install, or connect again
#   install.sh --uninstall
set -euo pipefail

HUB="" CODE="" PIN="" REMOVE=0
DIR=/opt/backup-hub-agent
UNIT=/etc/systemd/system/backup-hub-agent.service
CONFIG=/etc/backup-hub-agent.json

say()  { printf '\033[36m➜\033[0m %s\n' "$*"; }
good() { printf '\033[32m✓\033[0m %s\n' "$*"; }
die()  { printf '\033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --hub)  HUB="${2:?}"; shift 2 ;;
    --code) CODE="${2:?}"; shift 2 ;;
    --pin)  PIN="${2:?}"; shift 2 ;;
    --uninstall) REMOVE=1; shift ;;
    *) die "unknown option: $1" ;;
  esac
done

[ "$(id -u)" -eq 0 ] || die "run this as root"
command -v systemctl >/dev/null || die "systemd is needed"

if [ "$REMOVE" = 1 ]; then
  systemctl disable --now backup-hub-agent 2>/dev/null || true
  rm -f "$UNIT" "$CONFIG" "$DIR/agent.py"
  rmdir "$DIR" 2>/dev/null || true
  systemctl daemon-reload
  good "the agent was removed; the panel was not touched"
  exit 0
fi

[ -n "$HUB" ] && [ -n "$CODE" ] || die "--hub and --code are needed"

if ! command -v python3 >/dev/null; then
  say "installing python3"
  if command -v apt-get >/dev/null; then apt-get update -qq && apt-get install -y -qq python3
  elif command -v dnf >/dev/null; then dnf install -y -q python3
  elif command -v yum >/dev/null; then yum install -y -q python3
  else die "install python3 first"; fi
fi
python3 -c 'import sys; sys.exit(sys.version_info < (3, 7))' || die "python 3.7 or newer is needed"

say "downloading the agent"
install -d -m 700 "$DIR"
# The certificate is compared before a byte of the file is used, so a self-signed hub is as safe as a public one.
python3 - "$HUB" "$PIN" "$DIR/agent.py.new" <<'PY'
import hashlib, http.client, ssl, sys
from urllib.parse import urlparse
hub, pin, target = urlparse(sys.argv[1]), sys.argv[2].lower(), sys.argv[3]
if hub.scheme == "https":
    context = ssl.create_default_context()
    if pin:
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    link = http.client.HTTPSConnection(hub.hostname, hub.port or 443, timeout=30, context=context)
    link.connect()
    if pin and hashlib.sha256(link.sock.getpeercert(binary_form=True)).hexdigest() != pin:
        sys.exit("the certificate of the hub is not the expected one")
else:
    link = http.client.HTTPConnection(hub.hostname, hub.port or 80, timeout=30)
link.request("GET", hub.path.rstrip("/") + "/agent/agent.py")
answer = link.getresponse()
body = answer.read()
if answer.status != 200 or not body.startswith(b"#!/usr/bin/env python3"):
    sys.exit("the hub did not give the agent (HTTP %d)" % answer.status)
open(target, "wb").write(body)
PY
mv -f "$DIR/agent.py.new" "$DIR/agent.py"
chmod 700 "$DIR/agent.py"

say "panels on this server:"
python3 "$DIR/agent.py" detect

say "connecting to the hub"
if [ -n "$PIN" ]; then python3 "$DIR/agent.py" enroll --hub "$HUB" --code "$CODE" --pin "$PIN"
else python3 "$DIR/agent.py" enroll --hub "$HUB" --code "$CODE"; fi

cat > "$UNIT" <<EOF
[Unit]
Description=Backup Hub agent
After=network-online.target docker.service
Wants=network-online.target

[Service]
ExecStart=$(command -v python3) $DIR/agent.py run
Environment=PYTHONUNBUFFERED=1
Restart=always
RestartSec=10
Nice=10
IOSchedulingClass=idle
UMask=0077

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable backup-hub-agent >/dev/null 2>&1
systemctl restart backup-hub-agent

# The client of the old version would send the same database a second time.
if systemctl list-unit-files xui-push-backup.timer 2>/dev/null | grep -q xui-push-backup; then
  systemctl disable --now xui-push-backup.timer >/dev/null 2>&1 || true
  good "the old push timer was switched off (its files are still there)"
fi

sleep 2
systemctl is-active --quiet backup-hub-agent || die "the service did not start: journalctl -u backup-hub-agent -n 30"
good "done. The first backup reaches the hub in about a minute."
