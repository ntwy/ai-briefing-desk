#!/usr/bin/env bash
# Manual, separate opt-in setup. Run as root from a directory with verified project files.
set -euo pipefail
umask 077
[[ $EUID -eq 0 && $# -eq 3 ]] || exit 2
win="$1"
server="$2"
pub_path="$3"
export LC_ALL=C
python3 -I - "$win" "$server" "$pub_path" <<'PY'
import sys,ipaddress,re,pathlib,json,subprocess
win,server,pub=sys.argv[1:]
def require(value):
    if not value:raise SystemExit('Operator preflight failed')
require(win!=server and all(ipaddress.ip_address(x) in ipaddress.ip_network('100.64.0.0/10') for x in (win,server)))
s=json.loads(subprocess.check_output(['tailscale','status','--json']))
require(s['BackendState']=='Running' and server in s['Self']['TailscaleIPs'])
require(len([p for p in s['Peer'].values() if win in p['TailscaleIPs'] and p['UserID']==s['Self']['UserID'] and p['Online'] and not p.get('Tags')])==1)
p=pathlib.Path(pub)
require(not p.is_symlink() and p.is_file() and re.fullmatch(r'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAI[A-Z0-9a-z+/]{43}',p.read_text().strip()))
PY
base=/var/lib/briefing-operator
force=/usr/local/libexec/briefing-ops
sudo=/etc/sudoers.d/briefing-operator
test -f /opt/ai-briefing/current/deploy/briefing-web.service
test -f /usr/bin/systemctl
test -x /usr/bin/sudo
test -x /usr/sbin/visudo
for f in "$base" "$force" "$sudo"; do
   if [[ -e "$f" || -L "$f" ]]; then echo 'Operator paths occupied';exit 3;fi
done
if getent passwd briefops >/dev/null || getent group briefops >/dev/null; then echo 'Operator account already exists';exit 4;fi
/usr/sbin/sshd -t
/usr/sbin/visudo -cq
/usr/sbin/visudo -cf briefing-operator.sudoers
/bin/sh -n briefing-ops
ssh-keygen -l -f "$pub_path" | grep -q 'ED25519'
if [[ ! -d /usr/local/libexec ]]; then install -d -m 0755 -o root -g root /usr/local/libexec; fi
test ! -L /usr/local/libexec
test "$(stat -c '%U' /usr/local/libexec)" = root
install -o root -g root -m 0755 briefing-ops "$force"
useradd --system --user-group --no-create-home --home-dir "$base" --shell "$force" briefops
test "$(passwd -S briefops | awk '{print $2}')" = L
install -d -o root -g briefops -m 0750 "$base" "$base/.ssh"
printf '%s %s\n' "$win" "$server" > "$base/peers"
chown root:briefops "$base/peers"
chmod 0640 "$base/peers"
install -o root -g root -m 0440 briefing-operator.sudoers "$sudo"
/usr/sbin/visudo -cq
if /usr/bin/sudo -n -l -U briefops -- /usr/bin/systemctl restart ssh.service >/dev/null 2>&1; then
  echo 'Unexpected operator privilege'
  exit 6
fi
/usr/bin/sudo -n -l -U briefops -- /usr/bin/systemctl start briefing-backup.service >/dev/null
printf 'from="%s",restrict,command="%s" %s\n' "$win" "$force" "$(cat "$pub_path")" > "$base/.ssh/authorized_keys"
chown root:briefops "$base/.ssh/authorized_keys"
chmod 0640 "$base/.ssh/authorized_keys"
/usr/sbin/sshd -t
echo 'OPERATOR_INSTALLED'
