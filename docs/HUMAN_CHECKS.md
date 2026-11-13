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

- [ ] **Read the reason list of each classification** (CC1, CC5). Every sentence must carry a
  number you can check against its verdict card (d, CI, τ, seeds, or bootstrap P).
- [ ] **Open a share link logged out on your phone.** Use a private window. You should see the
  frozen report, no PDF, and nothing that needs a login. Revoke the link, reload, and check that
  it stops working.
- [ ] **Review the decisions marked PROVISIONAL** in `docs/stages/stage-4-plan.md`
  (U1–U14), especially U4 (ordering direction from the paper's own numbers) and U7 (assumed
  values cap a Study at Approximate).
- [ ] **CC1's learning rate.** The report should list it as a sensitivity candidate with the
  value the runs used. The answer key's hidden value is 0.0032.
- [ ] **Visual check of the report** at 375×812 and 1440×900. The e2e screenshots are in
  `frontend/test-results/screens/*-report.png` and `*-shared-phone.png`.

## Stage 5 — inference and the closed loop

- [ ] Open the CC1 DoD Study (title "DoD cc1_mlp", the newest one) and follow it from Revision 1
      (FAILED) to Revision 2 (INCONCLUSIVE) in the UI. Explain each step aloud, as in the demo:
      roles, screen, posterior (lr 8.18e-5, 90% [7.84e-5, 8.53e-5]), SBC, predictive check,
      validation before → after, decision, revision diff.
- [ ] Confirm the validation targets (Table 1 scalars, Figure 2, the ordering) were not used by
      inference: the panel's "Calibration" list shows only Figure 1 (training loss).
- [ ] On your phone, open the inference panel of any Study: no horizontal scroll; "reproduced"
      appears nowhere.
- [ ] Compare the Modal dashboard for 12–13 Nov with `backend/tests/recordings/modal_spend.jsonl`
      (Stage 5 total $3.2291).
- [ ] Decide on the local tool permissions (security audit M4): `modal *`, `uv run modal *`,
      `uv run alembic downgrade *`, `gh *`, `git merge *`, `git rebase *`, `docker compose down*`
      are allowed without asking. Keep or move back to "ask".
