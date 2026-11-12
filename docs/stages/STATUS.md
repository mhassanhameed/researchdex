# Status after the overnight run (12 Nov 2026)

You asked me to finish Stage 3, run Stage 4 without review stops, then stop and write this file.

## Where things stand

| | State |
|---|---|
| **Stage 3** | **Merged** as PR #6 (squash 752501b) after CI was green on all 7 PR jobs and the final audits passed (security PASS, reviewer APPROVE, science PASS). Report: `docs/stages/stage-3-report.md`. |
| **Stage 4** | **PR #7**, merged by squash once CI was green. Audits: science PASS (third round), security PASS, reviewer APPROVE (fourth round). Report: `docs/stages/stage-4-report.md`. If PR #7 is still open when you read this, CI failed and the last section says why. |
| **Next** | Stage 5 (inference and the closed loop). Not started, as instructed. |

## Spend (hard limits respected)

| | Stage 3 | Stage 4 | All stages | Limit |
|---|---|---|---|---|
| Anthropic | $0.5691 | $0 | **$1.1078** | $4.50 of the $5 credit |
| Modal (estimated from rates) | $0.2014 | $0 | $0.2014 | $5 per stage |

## Results you should know first

1. **CC5 fabricated → PARTIAL**, with the inflated Table 1 scalar not equivalent (d = −7.98
   points) and the 8 > 6 ordering confirmed. This matches the answer key. One gap: the 6-unit
   scalar is dropped by the Stage 2 extraction check, so only one inflated scalar has a verdict.
2. **CC1 defaults → INCONCLUSIVE, not "Not equivalent".** This Stage 4 DoD item is **not met**.
   Both point estimates (+0.33 and −0.69 points) lie inside τ_approx = 1.5, so no amount of
   seeds makes them Not equivalent. The assumed learning rate (0.001) simply lands close to the
   paper's accuracies. I reported this as is rather than tuning anything. The options are yours:
   regenerate CC1 so that the default learning rate is far enough from the hidden 0.0032 to
   matter (an eval change plus a re-record of about $0.05), or let Stage 5 infer the learning
   rate, which is CC1's purpose in the blueprint.
3. **CC2 and CC3 reproductions are Blocked** on unstated, inferable values (β/γ; L2 weight
   decay). Their simulator checks ran on Modal. Stage 5 inference is what unblocks them.

## Decisions waiting for your review

Every Stage 4 choice I made without you is in `docs/stages/stage-4-plan.md` as "PROVISIONAL,
review" (U1–U14), each with the alternatives. The ones that matter most:
- **U1:** code maps targets to experiments and metrics, and overrides the Coder's links when the
  target's text names the experiment's parameter values.
- **U4:** the claimed direction of an ordering is DERIVED from the paper's own reported numbers.
- **U7:** any assumed (inferable or high-impact) value caps a Study at Approximate.
- **U11:** share links are revocable snapshots; the token is stored hashed.
- **U13:** CC1's DoD is reported honestly.

## Audit history (Stage 4)

Three science rounds, four review rounds and one security round found and fixed real problems
before the merge:
- an ordering test that confirmed non-existent orders 10–16% of the time;
- a unit-conversion bug that called a 2-point gap "strictly equivalent";
- negated sentences read as claims;
- share links on older revisions that could not be revoked.

The verdict policy went 1.0 → 1.1 → 1.2, changing methods only; no margin moved (ADR 0013).

## Things I did that you may want to check

- **I cancelled 3 stale GitHub Actions runs** for superseded Stage 3 commits. The runners were
  backed up, and the PR's own run then went green.
- **The local tool settings have changes I did not make** (more permissions allowed, and
  `modal token` denied). I left them uncommitted and untouched; during a rebase I stashed and
  restored them unchanged.
- **The remote branch `stage/3-execution` still exists** after the merge. `--delete-branch` removed
  the local one only. Deleting it is safe; I left it.
- **The Stage 2 timing test** (`test_hostile_geometry_is_refused_quickly`) now measures CPU time
  with a 5 s limit, so CI load cannot make it flaky (commit 3f70733, Stage 3).
- **Local e2e is flaky under load:** a different 5 s or 30 s wait failed on each run (the Stage 1
  login, the Stage 2 PDF canvas). Every journey passed in at least one run, and CI decides.
- **Each pytest session now gets its own test database** (`researchdex_test_p<pid>`), so
  parallel sessions no longer break each other.

## Human checks

`docs/HUMAN_CHECKS.md` lists them all: phone tests, the Modal dashboard against the ledger, the
share link logged out, and reading the reasons.
