#!/usr/bin/env bash
set -euo pipefail
base=/opt/ai-briefing
[[ $EUID == 0 ]] || exit 2
prev=$(readlink -f "$base/previous" || true)
[[ "$prev" == "$base"/releases/* && -x "$prev/.venv/bin/python" && -f "$prev/deploy/briefing-web.service" ]] || { echo 'No prior release. Follow first-install rollback in RUNBOOK.md';exit 3; }
version=$(python3 -c "import sqlite3; print(sqlite3.connect('file:/var/lib/ai-briefing/briefing.sqlite?mode=ro',uri=True).execute('pragma user_version').fetchone()[0])")
[[ "$version" == "$(find "$prev/migrations" -name '*.sql' | wc -l)" ]] || { echo 'Schema differs; recover the pre-update snapshot to a new directory first';exit 4; }
systemctl start briefing-backup.service
systemctl stop briefing-collect.timer briefing-backup.timer briefing-collect.service briefing-web.service
ln -sfnT "$prev" "$base/current.next"
mv -Tf "$base/current.next" "$base/current"
for unit in "$prev"/deploy/*.service "$prev"/deploy/*.timer; do
  install -m 0644 "$unit" "/etc/systemd/system/$(basename "$unit")"
done
systemctl daemon-reload
systemctl start briefing-web.service briefing-collect.timer briefing-backup.timer
systemctl is-active briefing-web.service briefing-collect.timer briefing-backup.timer
