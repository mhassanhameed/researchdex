# Contract changelog

Every change to `backend/app/contracts/` gets a line here. Breaking changes bump
`SCHEMA_VERSION` in `backend/app/contracts/common.py`.

## 0.1.0 (2026-10-13)

- Added `EventIn` / `Event` envelope: `schema_version`, `run_id`, `paper_id`, `agent`,
  `type`, `ts` (UTC), `payload` (strict JSON, max 1 MB), and `seq` (gap-free per run,
  assigned by the event store).
- Added `EventType`: all Appendix A event types plus `run_failed`.
- Added `AgentName`: orchestrator, extractor, coder, shadow, verifier, claims, runner,
  explainer, system.
