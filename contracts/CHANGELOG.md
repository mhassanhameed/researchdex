# Contract changelog

Every change to `backend/app/contracts/` gets a line here and bumps `SCHEMA_VERSION`
in `backend/app/contracts/common.py`: minor for additions, major for breaking changes.

## 0.31.0 (2026-12-16)

Additions only (prepared datasets come from one registry).

- `ReproducibilityProfile.prepared_datasets`: the paper's datasets that are prepared here
  (registry names), decided by code. `data_availability` keeps describing the paper's data as a
  whole, so "public, needs a manual download" no longer reads as "not available here".
- `ConfigDiff.setup_difference`: a run is set up differently from the paper in a known way (the
  prepared Cora has no Planetoid split). It limits the class to Approximate at most.

## 0.30.0 (2026-12-07)

Additions only (UI round 2: experiments are named in words, not by their ids).

- `ComparisonOut.experiment_names`, `ExecutionOut.experiment_names` (`{experiment id: name}`)
  and `RunOut.experiment_name`: read by code from the plan's parameter values ("64 hidden
  units"), an ordinal when no value tells the experiments apart. Added when served; a stored
  report snapshot does not hold them.
- `MetricSeriesOut.label`: the paper's words for a logged metric when the comparison reads a
  target from that series (same mapping as the verdicts), else null.

## 0.29.0 (2026-12-07)

Additions only, so a minor bump (UI round 2: deleting Studies).

- `DELETE /studies/{id}?stop=` → `StudyDeleteOut` (`outcome`: `deleted` or `stopping`); a Study
  that is still working is refused with 409 `study_active` unless `stop=true`.
- Ops invites (admins): `GET /ops/invites` → `InviteList` of `InviteOut` (`id` = SHA-256 of the
  code, `hint` = its first 4 characters, `expires_at`, `created_by`); `POST /ops/invites`
  (`InviteCreateRequest`: `days` 1 to 30) → `InviteCreatedOut` (the code, once);
  `DELETE /ops/invites/{id}`.
- `POST /studies/delete` (`BulkDeleteRequest`: up to 50 ids, `stop`) → `BulkDeleteOut`, one
  `BulkDeleteItem` per id (`deleted`, `stopping`, `not_found`, `active`, `failed`).
- `DeleteOutcome`.
- `StudyOut.paper_title` (the paper's extracted title, when known) and `StudyOut.classification`
  (the current revision's whole-paper class, only once the Study is finished; never the scoped
  class), for the studies list.

## 0.28.0 (2026-12-06)

No field added or removed; a minor bump because one field's meaning is corrected.

- `ComparisonOut.settings` now counts each **distinct setting** once per run label. It used to
  add one per run, so ten runs sharing three assumed settings read "30" (found on the Results
  page during the UI overhaul's screenshot review). A setting labelled differently in different
  runs is counted under each label; entries without a path or label are skipped.

## 0.27.0 (2026-12-06)

Additions only, so a minor bump ("Continue with Google", ADR 0017).

- `AuthState.method` ("password" or "google": how the session signed in).
- `AuthProviders` (`GET /auth/providers`): whether Google sign-in is offered.
- Routes outside the versioned API: `GET /api/auth/google/start` and
  `GET /api/auth/google/callback` (redirects only, not in the OpenAPI schema).

## 0.26.0 (2026-12-06)

Additions only, so a minor bump (UI overhaul).

- `ImplementationOut.origin`, `.failure_reason`, `.created_at`; `ImplementationVersionOut`,
  `ImplementationViewOut` (`GET /studies/{id}/implementation`) and the text file endpoint
  `GET /studies/{id}/implementation/{implementation_id}/files/{name}`.
- `RunOut.implementation_id` and `RunOut.artifacts_note` (the "files not kept" note, split out of
  `failure_detail`; an expected limit, not a failure). **Changed meaning:** `RunOut.failure_detail`
  no longer contains that note (the stored column is unchanged).
- `UsageOut`, `LlmUsageOut`, `ComputeUsageOut` (`GET /studies/{id}/usage`).
- `ImplementationVersionOut.files`; `InferenceStudyOut.created_at` (attempts listed with dates).
- `app/contracts/overview.py`: the paper overview (`PaperOverviewOut`, `GET`/`POST
  /studies/{id}/overview`) and questions (`AskRequest`, `QuestionOut`, `/studies/{id}/questions`).

## 0.25.0 (2026-12-06)

Output types narrowed to existing enums (same values on the wire), so a minor bump. UI overhaul:
the frontend's plain-language terms are checked against every enum in the schema.

- `StudyOut.status` is the `StudyStatus` enum (moved from `app/studies/states.py` to
  `app/contracts/studies.py`; `states.py` re-exports it).
- `ParameterOut.label` is `ProvenanceLabel`; `TargetOut.kind` is `TargetKind`.

## 0.24.0 (2026-11-17)

Additions only, so a minor bump.

- `ImplementationOut.repository` (`RepositoryOut`): a repository-mode implementation's pinned source
  and its README's own notes on reproducing the paper, verbatim (a Stage 6 known issue).

## 0.23.0 (2026-11-17)

Additions only, so a minor bump.

- `AddDeviationRequest` and `POST /studies/{id}/deviations` (Stage 7): a known deviation of the
  reproduction from the paper, recorded as ASSUMED with its reason under `deviation.*`.

## 0.22.0 (2026-11-16)

Additions only, so a minor bump.

- The Lab (Stage 7, F22): `LabOut`, `LabParameterOut`, `LabExperimentOut`, `LabRunOut`,
  `LabRunRequest`; run purpose `lab` (exploratory, never comparable).
- Error code `demo_mode` (HTTP 503) when `DEMO_MODE=true`.

## 0.21.0 (2026-11-16)

Additions only, so a minor bump.

- `app/contracts/ops.py` (Stage 7, admin-only Ops page): `OpsSummaryOut` (runs and Studies by
  status, queued jobs, spend per day and per Study over 7 days, recent failures) and the compute
  kill switch `ComputePauseOut` / `ComputePauseRequest`.
- Error codes `rate_limited` and `quota_exceeded` (HTTP 429 with `Retry-After`), and `forbidden`
  (403).

## 0.20.0 (2026-11-14)

Additions only, so a minor bump.

- `ComparisonOut.scoped` (`ScopedClassOut`, `ExcludedTargetOut`) and
  `RevisionSummary.scoped_classification`: verdict policy 1.3's class within a scope approved
  before any run, shown as "<class> within approved scope" with every excluded target, next to
  the whole-paper class (never instead of it). Decided after Stage 6's CC4 result (disclosed).

## 0.19.0 (2026-11-14)

Additions only, so a minor bump.

- `TargetOut.origin` gains `operator`: a target added from the paper by an agent operating the
  owner's account (automation), never presented as the owner's (Stage 7, U-S6-5 decision).
- `TargetOut.confirmed_actor`: the operator that confirmed a target on the owner's account;
  null when the owner confirmed it in person.

## 0.18.0 (2026-11-14)

Additions only, so a minor bump.

- `Reduction`, `ReductionManifest` and `PlanEntry.manifest`: an L2 entry's declared reductions
  (each value REDUCED, with its factor and why); `comparable_to_paper` is always false.

## 0.17.0 (2026-11-14)

Additions only, so a minor bump.

- `AddTargetRequest` and `TargetOut.origin` (`extracted` | `user`): the owner can add a scalar
  target from the paper before confirmation; code checks its quote and value exactly as it
  checks the Extractor's targets (`POST /studies/{id}/targets`).
- `AddParameterRequest`: the owner can add (or correct with evidence) one ledger value from the
  paper; accepted only as STATED after the Extractor's parameter checks; a new ledger set
  supersedes the previous one (`POST /studies/{id}/parameters`).

## 0.16.0 (2026-11-13)

Additions only, so a minor bump (Stage 6, segmented runs and measured pilots).

- Telemetry: `ProgressRecord` (`progress`: done of total units), `RestoredRecord` (`restored`: the
  run resumed from checkpoint n), and `CheckpointRecord.n` (harness 0.2.0 numbers its checkpoints).
- Event `run.resumed` with `RunResumedPayload` (a segment ended and the run goes on from a
  checkpoint; the segment's cost is charged).
- `PlanEntry.pilot_note`: how the L1 pilots measured the entry's cost and chose its hardware.

## 0.15.0 (2026-11-13)

Additions only, so a minor bump.

- `InferenceDecision.ENGINE_FAILED` (`engine_failed`): the engine or the inference step crashed.
  Stage 5 folded these into `not_possible`; they are now a visible engine error of their own.

## 0.14.0 (2026-11-12)

Additions only, so a minor bump.

- Inference contracts (Stage 5): `InferenceRoundPayload` and `InferenceDecidedPayload` (events
  `inference.round`, `inference.decided`), and the API view `InferenceStudyOut` with
  `RoleOut`, `PosteriorParameterOut`, `ValidationChangeOut` and the enums `InferenceStatus`,
  `InferenceDecision`, `Identifiability`.
- `InferencePreviewOut` (with `UnknownOut`) and `InferenceStartRequest` (`roles`, at most 500; `approve_additional_usd`, added to what was spent) for "Infer missing
  details", and `RevisionDiffOut` (with `LedgerChangeOut`, `VerdictChangeOut`) for the revision
  diff.

## 0.13.0 (2026-11-12)

Additions only, so a minor bump.

- New comparison contracts (Stage 4): `VerdictOut`, `HypothesisOut`, `ComparisonOut` (the report
  body), `ReportOut`, `RevisionSummary`, `ShareLinkOut`, `EvidenceRef`, and the enums
  `VerdictOutcome` and `StudyClassName` (API responses; events reuse `StudyClassifiedPayload`).

## 0.12.0 (2026-11-11)

Additions only, so a minor bump.

- `ConfigDiff` gains `run_label` (the label of the value a run uses) and `inferable`.
- `PlanOut` gains `needed_values`: inferable values nobody stated, settable at the gate.

## 0.11.0 (2026-11-11)

Additions only, so a minor bump.

- New execution contracts (Stage 3): `TelemetryLine` (the strict `@@rdx` record union: start,
  metric, health, artifact, checkpoint, end, error), `PlanEntry` and `ExperimentPlanEntries` (with
  `ConfigDiff` and `NotRun`), and the payloads `PlanCreatedPayload`, `ImplementationPayload`,
  `RunStartedPayload`, `RunMetricsPayload` and `RunFinishedPayload`.
- New event types: `plan.approval_requested`, `plan.decided`, `implementation.generated`,
  `implementation.repair_round`. `run.metric` now carries a batch of points (`RunMetricsPayload`).

## 0.10.0 (2026-11-10)

Additions only, so a minor bump.

- `LedgerEntry` and `ParameterOut` gain `default_source`. A STATED `LedgerEntry` must have evidence.

## 0.9.0 (2026-11-10)

Additions only, so a minor bump.

- `FigureOut` gains `y_scale`, so a chart uses the scale the paper's figure uses.

## 0.8.0 (2026-11-10)

Additions only, so a minor bump.

- Added the Study understanding API bodies: `StudyUnderstanding` and its parts, and
  `ConfirmTargetsRequest`.
- `StudyOut` gains `failure_reason`.

## 0.7.0 (2026-11-10)

Additions only, so a minor bump.

- `StudyTransitionPayload` gains `reason`, set when a Study fails.
- Added `CheckedExtraction`.

## 0.6.0 (2026-11-09)

Additions only, so a minor bump.

- Added the Extractor contracts: `ExtractionProposal`, `MethodSpec`, `LedgerEntry`,
  `ReproducibilityProfile`, and the `ProvenanceLabel` enum with the seven labels.

## 0.5.0 (2026-11-09)

Additions only, so a minor bump.

- Added the blueprint §14 dotted event types and `study.transitioned`.
- Added typed payloads `StudyTransitionPayload`, `RevisionCreatedPayload` and
  `StudyClassifiedPayload`.
- Serialization schemas now list fields with defaults as required, since responses always
  include them.
- `run_id` on Study events holds the Study id: it means "stream id" (ADR 0003).

## 0.4.0 (2026-11-09)

Additions only, so a minor bump.

- Added the Study API bodies: `ArxivImportRequest`, `StudyOut`, `StudyList`.

## 0.3.0 (2026-11-09)

Additions only, so a minor bump.

- Added the auth API bodies: `RegisterRequest`, `LoginRequest`, `UserOut`, `AuthState`.

## 0.2.0 (2026-10-19)

Additions only (no existing field changed), so a minor bump.

- Added `StreamMessage`: the WebSocket frames on `/api/v1/runs/{run_id}/events`, a
  union discriminated by `kind`: `event` (wraps an `Event`), `replay_complete`
  (`last_seq`), `heartbeat` (`ts`).
- Added `EventPage`: REST replay page (`events`, `last_seq`, `has_more`).
- Fake-run payload shapes (`app/core/events/fake.py`) are documented as provisional;
  each producer replaces them with a typed payload contract when its agent is real.

## 0.1.0 (2026-10-13)

- Added `EventIn` / `Event` envelope: `schema_version`, `run_id`, `paper_id`, `agent`,
  `type`, `ts` (UTC), `payload` (strict JSON, max 1 MB), and `seq` (gap-free per run,
  assigned by the event store).
- Added `EventType`: all Appendix A event types plus `run_failed`.
- Added `AgentName`: orchestrator, extractor, coder, shadow, verifier, claims, runner,
  explainer, system.
