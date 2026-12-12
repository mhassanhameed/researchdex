# Documentation

Start with the [project README](../README.md).

## Design and decisions

| Document | What |
|---|---|
| [BLUEPRINT.md](BLUEPRINT.md) | The full design: pipeline, contracts, trust model, stages |
| [adr/](adr/) | Architecture decision records (below) |
| [EVALUATION_PLAN.md](EVALUATION_PLAN.md) | The pre-registered evaluation (E1–E9), with every version |
| [design/direction.md](design/direction.md) | Visual design direction of the UI |

## Running and operating

| Document | What |
|---|---|
| [SETUP.md](SETUP.md) | Developer setup |
| [RUNBOOK.md](RUNBOOK.md) | Production: VM setup, deploy, rollback, backups, restore, offline demo |
| [HUMAN_TEST_WALKTHROUGH.md](HUMAN_TEST_WALKTHROUGH.md) | End-to-end check of CC1 in the browser on local Docker |
| [stages/STATUS.md](stages/STATUS.md) | Current status: releases, image digests, deploy commands |

## Learning the code base

| Document | What |
|---|---|
| [TEAM_GUIDE.md](TEAM_GUIDE.md) | Team guide: how the system fits together, with exercises |
| [guides/01-database-and-events.md](guides/01-database-and-events.md) | The database and the live event system |
| [ui/motion/README.md](ui/motion/README.md) | Motion captures of the UI; screenshots are in `ui/screenshots/` |

## Architecture decision records

- [ADR 0001: Foundations (stack, models, contracts, papers)](adr/0001-foundations.md)
- [ADR 0002: Event storage and live streaming](adr/0002-event-streaming.md)
- [ADR 0003: Reproduction loop, Parameter Ledger and event stream ids](adr/0003-reproduction-loop-and-ledger.md)
- [ADR 0004: Compute and sandboxing](adr/0004-compute.md)
- [ADR 0005: Verdict policy](adr/0005-verdict-policy.md)
- [ADR 0006: Inference of missing details](adr/0006-inference.md)
- [ADR 0007: Orchestration and Study states](adr/0007-orchestration.md)
- [ADR 0008: Deployment and object storage](adr/0008-deployment-and-storage.md)
- [ADR 0009: Sonnet for extraction during Stage 2](adr/0009-sonnet-for-extraction.md)
- [ADR 0010: Long pipeline steps and PDF parser isolation](adr/0010-long-steps-and-parser-isolation.md)
- [ADR 0011: Statistics for target verdicts, Study precedence, and the CC5 answer key](adr/0011-verdict-statistics-and-study-precedence.md)
- [ADR 0012: Compute backends, the local sandbox, and Stage 3 security rules](adr/0012-compute-backends-and-sandbox.md)
- [ADR 0013: The verdict engine, classification and shared reports (Stage 4)](adr/0013-verdict-engine-and-reports.md)
- [ADR 0014: Segmented runs, measured pilots, repository mode and Reproduction Packages (Stage 6)](adr/0014-segments-pilots-repositories-packages.md)
- [ADR 0015: Production deployment, live model calls, storage and backups](adr/0015-production-deployment.md)
- [ADR 0016: Production region and the provider-reachability deploy check](adr/0016-production-region.md)
- [ADR 0017: "Continue with Google" (OpenID Connect)](adr/0017-google-sign-in.md)

## Project history

Stage plans, reports and working logs, kept as they were written: [history/](history/README.md).
