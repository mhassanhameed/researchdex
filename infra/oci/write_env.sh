#!/usr/bin/env bash
# Write /opt/researchdex/.env on the VM. Run it ON the VM, as the login user:
#
#   bash /opt/researchdex/write_env.sh <public host name> [keys file]
#
# It generates the database and object-store passwords on the VM and needs the model provider
# key, the Modal token and a GitHub token limited to read:packages (Docker pulls the private
# images from GHCR with it). Without a keys file it asks for each with hidden input. A keys file
# (mode 600) holds ANTHROPIC_API_KEY=, MODAL_TOKEN_ID=, MODAL_TOKEN_SECRET= and GHCR_TOKEN= lines;
# RDX_ACME_EMAIL in the environment then replaces the e-mail prompt. Nothing it reads or
# generates is printed. The .env is mode 600. It refuses to overwrite an existing .env: the
# database keeps the password it was created with.
set -euo pipefail

host=${1:?usage: write_env.sh <public host name, e.g. 203-0-113-7.sslip.io> [keys file]}
keys=${2:-}
env_file=${RDX_ENV_PATH:-/opt/researchdex/.env}
[ ! -e "$env_file" ] || { echo "$env_file exists; move it away first if you really mean to replace it" >&2; exit 1; }

ask_secret() { # ask_secret <variable> <prompt> <name in the keys file>
  local value=""
  if [ -n "$keys" ]; then
    value=$(sed -n "s/^$3=//p" "$keys" | head -1 | tr -d '\r')
    value=${value#[\"\']}; value=${value%[\"\']}
    [ -n "$value" ] || { echo "$3 is missing or empty in $keys" >&2; exit 1; }
  fi
  while [ -z "$value" ]; do read -rsp "$2: " value; echo; done
  printf -v "$1" '%s' "$value"
}

if [ -n "$keys" ]; then
  [ "$(stat -c %a "$keys")" = 600 ] || { echo "$keys must be mode 600" >&2; exit 1; }
fi
acme_email=${RDX_ACME_EMAIL:-}
[ -n "$acme_email" ] || read -rp "E-mail for Let's Encrypt expiry notices: " acme_email
[ -n "$acme_email" ] || { echo "an e-mail is required" >&2; exit 1; }
ask_secret anthropic_key "Model provider API key (hidden)" ANTHROPIC_API_KEY
ask_secret modal_id "Modal token ID (hidden)" MODAL_TOKEN_ID
ask_secret modal_secret "Modal token secret (hidden)" MODAL_TOKEN_SECRET

gh_user=${RDX_GHCR_USER:-mhassanhameed}
ask_secret gh_token "GitHub token with read:packages only (hidden)" GHCR_TOKEN
printf '%s' "$gh_token" | docker login ghcr.io -u "$gh_user" --password-stdin >/dev/null
unset gh_token
echo "== docker is logged in to ghcr.io"

umask 077
tmp=$(mktemp "$env_file.XXXXXX")
cat >"$tmp" <<EOF
# Written by write_env.sh on $(date -u +%F). Mode 600; never copy it off this VM.

# ---- edge
RDX_HOST=$host
RDX_ACME_EMAIL=$acme_email
RDX_REGISTRY=ghcr.io/mhassanhameed

# ---- data (generated on this VM)
POSTGRES_USER=researchdex
POSTGRES_DB=researchdex
POSTGRES_PASSWORD=$(openssl rand -hex 32)
S3_ACCESS_KEY=researchdex
S3_SECRET_KEY=$(openssl rand -hex 32)
S3_BUCKET=researchdex

# ---- model calls
ANTHROPIC_API_KEY=$anthropic_key
LLM_MODE=live
LLM_STAGE=production
LLM_SPEND_CAP_USD=5.00
LLM_STAGE_CAP_USD=5.00
LLM_STUDY_TOKEN_BUDGET=2300000

# ---- compute on Modal
MODAL_TOKEN_ID=$modal_id
MODAL_TOKEN_SECRET=$modal_secret
COMPUTE_STAGE=production
COMPUTE_STAGE_CAP_USD=20.00
COMPUTE_STUDY_BUDGET_USD=5.00

# ---- public use
QUOTA_STUDIES_PER_DAY=5
QUOTA_LLM_TOKENS_PER_DAY=1500000
QUOTA_COMPUTE_USD_PER_DAY=10.00
RATE_LOGIN_PER_15MIN=10
RATE_REGISTER_PER_HOUR=5
RATE_UPLOAD_PER_HOUR=10
RATE_PACKAGE_PER_HOUR=6
RATE_SHARE_PER_HOUR=20

# ---- Google sign-in off (both empty hides the button)
GOOGLE_OAUTH_CLIENT_ID=
GOOGLE_OAUTH_CLIENT_SECRET=

DEMO_MODE=false
EOF
unset anthropic_key modal_id modal_secret
chmod 600 "$tmp"
mv "$tmp" "$env_file"
echo "== wrote $env_file (mode $(stat -c %a "$env_file")); its contents were not shown"
