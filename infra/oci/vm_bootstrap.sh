#!/usr/bin/env bash
# One-time preparation of the Oracle Cloud VM (Ubuntu 24.04, Arm or x86). Holds no secret.
#
#   ssh <vm> 'sudo bash -s' < infra/oci/vm_bootstrap.sh
#
# Idempotent. Opens 80 and 443 in the host firewall (Oracle's Ubuntu images reject everything
# but 22 in iptables, in addition to the VCN security list), installs Docker from Docker's own
# apt repository, creates /opt/researchdex and /var/backups/researchdex for the login user and
# adds the nightly backup to that user's crontab. The secrets are written afterwards, by the
# owner, with infra/oci/write_env.sh.
set -euo pipefail

user=${RDX_VM_USER:-ubuntu}
rules=/etc/iptables/rules.v4

# 1. Host firewall, before Docker exists: the saved file must never hold Docker's own chains.
for port in 80 443; do
  rule=(INPUT -p tcp -m state --state NEW -m tcp --dport "$port" -j ACCEPT)
  iptables -C "${rule[@]}" 2>/dev/null || iptables -I "${rule[@]}"
  if [ -f "$rules" ] && ! grep -q -- "--dport $port -j ACCEPT" "$rules"; then
    # Before the first INPUT reject, so the rule survives a reboot.
    sed -i "0,/^-A INPUT .*-j REJECT/s//-A INPUT -p tcp -m state --state NEW -m tcp --dport $port -j ACCEPT\n&/" "$rules"
  fi
done
echo "== firewall: 80 and 443 open"

# 2. Docker (docker-ce + the compose plugin), docs/RUNBOOK.md "One-time VM setup".
if ! command -v docker >/dev/null; then
  apt-get update -q
  apt-get install -y -q ca-certificates curl
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
usermod -aG docker "$user"
systemctl enable --now docker >/dev/null
echo "== docker: $(docker --version)"

# 3. Directories owned by the login user.
install -d -o "$user" -g "$user" /opt/researchdex /var/backups/researchdex
echo "== directories ready"

# 4. Nightly local backup at 21:30 UTC (backup.sh arrives with the first `make deploy`).
line='30 21 * * * /opt/researchdex/backup.sh >> /var/backups/researchdex/backup.log 2>&1'
current=$(crontab -u "$user" -l 2>/dev/null || true)
if ! grep -qF '/opt/researchdex/backup.sh' <<<"$current"; then
  printf '%s\n%s\n' "$current" "$line" | sed '/^$/d' | crontab -u "$user" -
fi
echo "== nightly backup scheduled (21:30 UTC)"
