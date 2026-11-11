# Human checks

These checks need a person: a phone, eyes, or an account. They were written down instead of
blocking the work. Tick them off and note anything wrong next to the item.

## Stage 3: experiment generation and controlled execution

- [ ] **A live curve on your phone.** Start the stack (`make up`, worker with
  `COMPUTE_BACKEND=docker`) and upload `library/cc1_mlp`. Approve the plan, then open the Study
  on a phone (375 px). Curves should update while runs are going, with no horizontal scroll.
- [ ] **Run detail.** Open one run. Check that hardware, packages, seed, fidelity, cost with
  its basis ("estimated from rates"), the config diff against the ledger and the log tail are
  all shown. A simulate probe must say "simulator check, not a reproduction".
- [ ] **The cache label.** Re-run the same Study. Runs should show "reused from run … (date,
  hardware)", and the re-run button should start a fresh run.
- [ ] **Modal dashboard against the ledger.** Compare the Modal dashboard's usage for
  2026-11-11/12 with `backend/tests/recordings/modal_spend.jsonl`. The ledger's figures are
  estimated from published rates, so they should be close to the dashboard but not equal.
- [ ] **Approve and deny above a lowered threshold.** Set `COMPUTE_APPROVAL_USD=0.0001`, start
  a Study, and check that the plan waits. Approve one and deny another, and check the audit
  log.
- [ ] **Implementation choices at the gate.** For CC1, the plan lists the unstated choices
  (init scheme and others) labelled DEFAULTED or ASSUMED. Override one and check that the run's
  config diff shows it as USER_CONFIRMED.

## Stage 4: comparison, classification, diagnosis v1, report

(Added when Stage 4 lands.)
