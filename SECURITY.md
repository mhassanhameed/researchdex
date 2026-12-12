# Security policy

ResearchDex runs code generated from research papers, so the sandbox boundary is the most
important security property of the system.

## Reporting a vulnerability

Please do **not** open a public issue. Use GitHub's private vulnerability reporting
(**Security → Report a vulnerability** in this repository) or contact the maintainer (Hassan)
directly. Include what you found, how to reproduce it, and its impact. You will get an answer
within a few days; please give us time to fix the issue before disclosing it.

## Scope

In scope:
- escaping the experiment or parser sandbox, or giving it network access or secrets;
- running generated or third-party code outside `app/compute` and its `ComputeBackend`;
- authentication, sessions, invites, share links, uploads and arXiv import;
- prompt injection through paper content that changes what code accepts as verified;
- leaking keys or other secrets through logs, events, reports or images.

## How the system is protected

- Untrusted code runs only in sandboxes (local Docker for development, Modal with gVisor in
  production) with no network and no secrets; the sandbox security suite (`make test-sandbox`)
  checks this against real containers.
- Model output is a typed proposal that code validates; paper text is passed to models as data.
- Secrets are never committed; only the `.env*.example` files are in git.
- Production images are pinned by digest: the VM refuses images whose digest differs from the
  one recorded by the release workflow (`docs/RUNBOOK.md`).
- Spend is limited by provider caps, per-user quotas and a kill switch on the Ops page.

## Supported versions

Only the latest release on `main` receives fixes.
