#!/usr/bin/env bash
# Run only in a release folder verified against the Windows build's SHA256SUMS.
set -euo pipefail
umask 027
base=/opt/ai-briefing
state=/var/lib/ai-briefing
etc=/etc/ai-briefing
service=briefdesk
release="$(pwd -P)"
[[ $EUID == 0 && $release =~ ^/opt/ai-briefing/releases/[a-zA-Z0-9._-]+$ ]] || { echo 'Unexpected release path or account'; exit 2; }
source /etc/os-release
[[ "$ID" == ubuntu && "$VERSION_ID" == 24.04 && "$(uname -m)" == x86_64 ]] || { echo 'This bundle needs Ubuntu 24.04 x86_64'; exit 2; }
test -f "$etc/desk.env" && test -f "$etc/backup.pub" || { echo 'Owner configuration or backup public key missing'; exit 3; }
sha256sum --quiet -c SHA256SUMS
test "$(df --output=avail -k /var | tail -1)" -gt 1200000 || { echo 'Less than 1.2 GB free';exit 4; }
if [[ -e "$base/current" && ! -L "$base/current" ]]; then echo 'Unmanaged directory';exit 5;fi
for unit in deploy/*.service deploy/*.timer; do
  if [[ ! -L "$base/current" && -e "/etc/systemd/system/$(basename "$unit")" ]]; then echo 'Service name already in use';exit 6;fi
done
if ! getent passwd "$service" >/dev/null; then
  useradd --system --user-group --no-create-home --home-dir "$state" --shell /usr/sbin/nologin "$service"
else
  test "$(getent passwd "$service" | cut -d: -f6,7)" = "$state:/usr/sbin/nologin" || { echo 'Unexpected existing account';exit 7; }
fi
if ! dpkg-query -s python3.12-venv 2>/dev/null | grep -q '^Status: install ok installed'; then
  export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
  apt-get -qq -o Acquire::Retries=2 update
  apt-get -y --no-install-recommends -o DPkg::Lock::Timeout=80 -o Acquire::Retries=2 install python3.12-venv
fi
install -d -o "$service" -g "$service" -m 0700 "$state" "$state/outbox" "$state/shots"
install -d -o root -g "$service" -m 0750 "$etc"
chown root:root "$etc/desk.env"
chmod 0600 "$etc/desk.env"
chown root:"$service" "$etc/backup.pub"
chmod 0640 "$etc/backup.pub"
umask 022
python3.12 -m venv .venv
.venv/bin/python -m pip --disable-pip-version-check install --no-index --find-links wheels --require-hashes -r requirements-linux.lock
.venv/bin/python -m pip check
chmod -R go-w "$release"
chmod -R a+rX "$release"
db_action=init
if [[ -L "$base/current" ]]; then
  db_action=migrate
  test -f "$state/briefing.sqlite" && test ! -L "$state/briefing.sqlite" || { echo 'Managed database missing';exit 9; }
  previous=$(readlink -f "$base/current")
  [[ "$previous" != "$release" && "$previous" == "$base"/releases/* ]] || { echo 'Refusing in-place replacement';exit 8; }
  systemctl start briefing-backup.service
  systemctl stop briefing-collect.timer briefing-backup.timer
  systemctl stop briefing-collect.service briefing-web.service
  ln -sfnT "$previous" "$base/previous"
elif [[ -e "$state/briefing.sqlite" ]]; then
  echo 'Existing database without a managed release, stop'
  exit 9
fi
umask 077
runuser -u "$service" -- env BRIEF_DATA="$state" PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m briefing "$db_action"
chmod 0600 "$state/briefing.sqlite"
runuser -u "$service" -- env BRIEF_DATA="$state" PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m briefing status
ln -sfnT "$release" "$base/current.next"
mv -Tf "$base/current.next" "$base/current"
for unit in deploy/*.service deploy/*.timer; do
  install -m 0644 "$unit" "/etc/systemd/system/$(basename "$unit")"
done
systemctl daemon-reload
systemd-analyze verify /etc/systemd/system/briefing-*.service /etc/systemd/system/briefing-*.timer
systemctl enable --now briefing-web.service
sleep 2
systemctl is-active --quiet briefing-web.service
test "$(curl --max-time 4 -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8767/)" = 403
echo BRIEFING_WEB_PROTECTED
if [[ -L "$base/previous" ]]; then
  systemctl enable --now briefing-collect.timer briefing-backup.timer
fi
