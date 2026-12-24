# ADR 0020: Production moves to Oracle Cloud (Frankfurt)

- **Status:** accepted
- **Date:** 2026-12-24
- **Deciders:** Hassan

## Context

The Azure credit that paid for the production VM (ADR 0015, region from ADR 0016) ran out.
Hassan has an Oracle Cloud Free Tier account with home region Frankfurt (`eu-frankfurt-1`),
which the Anthropic API serves. The Always Free allowance includes Arm (Ampere A1) capacity up
to 4 OCPU and 24 GB; the trial adds credit for 30 days. The production images are x86 only.

## Decisions

1. **One VM, as before.** Wanted: `VM.Standard.A1.Flex`, 2 OCPU, 12 GB, Ubuntu 24.04, 50 GB boot
   volume, public IP. Never more than 2 OCPU / 12 GB on A1. If A1 is out of capacity in every
   availability domain, one x86 flex VM of the same size runs on the trial credit instead.
   - **24 Dec 2026:** A1 was out of host capacity in all three Frankfurt availability domains
     (three rounds). Production runs on `VM.Standard.E5.Flex` (x86, 2 OCPU, 12 GB), so the
     images stay x86 only and the release workflow is unchanged. This VM lasts only as long as
     the trial credit (see Consequences).
2. **Host name `<ip with dashes>.sslip.io`**: `92-6-55-62.sslip.io`. Let's Encrypt issues
   certificates for it (Caddy obtains and renews them as before). A DuckDNS name is the
   fallback if that ever stops.
3. **Network.** VCN `researchdex-vcn`, public subnet `researchdex-subnet`, security list
   `researchdex-sl`: 80 and 443 from anywhere, 22 from the owner's current address only
   (`infra/oci/ssh_allow_my_ip.sh` rewrites it when that address changes). Oracle's Ubuntu image
   also rejects everything but 22 in the host's iptables; `infra/oci/vm_bootstrap.sh` opens 80
   and 443 there and makes it survive reboots.
4. **Secrets stay on the VM.** `infra/oci/write_env.sh` runs on the VM: it generates the database
   and object-store passwords there, reads the provider key, the Modal token and a
   `read:packages`-only GitHub token (hidden prompts or a mode-600 keys file), logs Docker in to
   GHCR and writes `/opt/researchdex/.env` (mode 600). It never prints a value and never
   overwrites an existing file.
5. **Everything else is unchanged:** the same `compose.prod.yml`, `deploy.sh`, image digest check,
   smoke and `anthropic-region` checks, and `backup.sh` with the nightly cron at 21:30 UTC.

## Consequences

- **The x86 VM stops when the trial ends**: 30 days from the account's start on
  24 Dec 2026, so about **23 Jan 2027**, or earlier if the trial credit is used up. The account
  is never upgraded to Pay As You Go, so Oracle then stops the instance. Before that date, move
  production to an A1 VM (same scripts; the release workflow then needs `linux/arm64` images
  too) and restore the latest backup, or move elsewhere.
- Backups are local to the VM (7 days). The Azure Blob offsite copy is no longer configured;
  copy a backup off the VM before any move.
- The Azure VM and its data are left untouched.
