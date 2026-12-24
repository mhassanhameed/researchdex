#!/usr/bin/env bash
# Let SSH (22) in from this machine's current public IP only, after it changed. Run locally:
#
#   infra/oci/ssh_allow_my_ip.sh
#
# Rewrites the ingress rules of the VCN security list "researchdex-sl" (OCI replaces the whole
# list): 80 and 443 from anywhere, 22 from <current IP>/32, ICMP for path-MTU discovery.
# Needs the OCI CLI signed in (oci setup bootstrap). The compartment is OCI_COMPARTMENT_ID, or
# the tenancy (root compartment) of the CLI profile OCI_CLI_PROFILE (default DEFAULT).
set -euo pipefail

name=${RDX_OCI_SECURITY_LIST:-researchdex-sl}
profile=${OCI_CLI_PROFILE:-DEFAULT}
compartment=${OCI_COMPARTMENT_ID:-$(awk -v p="[$profile]" '
  $0 == p { in_p = 1; next } /^\[/ { in_p = 0 }
  in_p && /^tenancy *=/ { sub(/^tenancy *= */, ""); print; exit }' "${OCI_CLI_CONFIG_FILE:-$HOME/.oci/config}")}
[ -n "$compartment" ] || { echo "no compartment: set OCI_COMPARTMENT_ID" >&2; exit 1; }

ip=$(curl -fsS --max-time 10 https://checkip.amazonaws.com | tr -d '[:space:]')
[[ "$ip" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || { echo "could not read the public IPv4 address" >&2; exit 1; }

sl=$(oci network security-list list --compartment-id "$compartment" --display-name "$name" \
  --query 'data[0].id' --raw-output)
[ -n "$sl" ] && [ "$sl" != "null" ] || { echo "security list $name not found" >&2; exit 1; }

tcp() { printf '{"protocol":"6","source":"%s","isStateless":false,"tcpOptions":{"destinationPortRange":{"min":%s,"max":%s}}}' "$1" "$2" "$2"; }
rules="[$(tcp 0.0.0.0/0 80),$(tcp 0.0.0.0/0 443),$(tcp "$ip/32" 22),\
{\"protocol\":\"1\",\"source\":\"0.0.0.0/0\",\"isStateless\":false,\"icmpOptions\":{\"type\":3,\"code\":4}}]"

oci network security-list update --security-list-id "$sl" --ingress-security-rules "$rules" \
  --force >/dev/null
echo "SSH (22) now allowed only from $ip; 80 and 443 open to all."
