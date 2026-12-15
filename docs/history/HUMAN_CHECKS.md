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
  2026-11-11/12 with `backend/tests/recordings/modal_spend_snapshot_2026-11-19.jsonl` (the live log until 19 Nov). The ledger's figures are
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
- [ ] **Review the decisions marked PROVISIONAL** in `docs/history/stage-4-plan.md`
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
- [ ] Compare the Modal dashboard for 12–13 Nov with `backend/tests/recordings/modal_spend_snapshot_2026-11-19.jsonl` (the live log until 19 Nov)
      (Stage 5 total $3.2291).
- [ ] Decide on the local tool permissions (security audit M4): `modal *`, `uv run modal *`,
      `uv run alembic downgrade *`, `gh *`, `git merge *`, `git rebase *`, `docker compose down*`
      are allowed without asking. Keep or move back to "ask".

## Stage 6: scale and depth

Run in this order. Evidence and context: `docs/history/stage-6-report.md`.

1. **CC4 owner additions (U-S6-5).**
   - Open the CC4 Study in the UI.
   - Check the targets: the Table 6 ResNet-20 target is "added by the owner", its quote and page
     are shown, and only it is confirmed.
   - Check the ledger: the five CIFAR values from p. 7 are STATED with their quotes.
   - Decide whether you would have made the same additions.
2. **CC4 GPU choice and stop gate.**
   - In the plan, read the pilot note: the measured seconds per epoch on L4 and T4, and the GPU
     chosen.
   - Compare the three full runs' cost with the Modal dashboard.
3. **Forced preemption (DoD 2).**
   - Open `eval/results/stage6/preempt_modal.json`: 5,125 of 5,125 points identical.
   - Optionally re-run `make preempt-dod backend=docker` (free).
4. **Reproduction Package (DoD 4).**
   - Download the package of the CC1 Docker Study from `GET /api/v1/studies/<id>/package` (or the
     API docs).
   - Unpack it anywhere and run `sh run.sh`. Every run should print IDENTICAL.
5. **Repository mode (DoD 3).**
   - Open the CC7 Study (Kipf & Welling, `tkipf/pygcn`).
   - Check that the implementation record shows the pinned commit and the README's disclaimer,
     and that the verdict on Cora is not Equivalent (pre-registered in EVALUATION_PLAN v1.8).
6. **EVALUATION_PLAN v2.** Read the v2 entry and its outcome: v2 missed its targets, so v1
   stays. You may want to decide whether the v1 check needs a different v2 attempt in Stage 7.
7. **Phone and desktop.** Look at the plan panel (pilot note, L2 manifest) and the target list
   (owner-added label) at 375 px and 1440 px. No interactive Playwright was available.
8. **Modal dashboard against the spend log** (`backend/tests/recordings/modal_spend_snapshot_2026-11-19.jsonl` (the live log until 19 Nov),
   stage-6). Note the one probe sandbox of about $0.001 that is outside the log (U-S6-15).

## Stage 7: deployment, hardening, evaluation, demo readiness

1. **The walkthrough.** `docs/HUMAN_TEST_WALKTHROUGH.md`, steps 1–6, on a phone-sized window and on
   a desktop. Tell me every place that confused you or scrolled sideways.
2. **Ops page and kill switch.** `make admin email=<your account>`, open `/ops`, pause compute
   with a reason, and check that a Study's next run waits; resume it. Check the audit row.
3. **The offline demo on your phone.** `make demo-export && make demo-preview`, then open
   `http://<laptop IP>:4173` on the phone. Check that the banner always says it is a recording, and
   that no button lets you upload or approve. CC4 is left out on purpose (Needs Hassan 5).
4. **The evaluation dashboard** (`/evaluation`). Check that every missed criterion reads "missed",
   and compare two numbers with `eval/results/stage7/*.json`.
5. **A SynthPaper answer key against its PDF.** Open `eval/synthpapers/out/s7/s7_mlp_05.pdf` and its
   `.answer_key.json`. Check that the stated values are what the text says, and that the ordering
   sentence matches the true runs (`claims.wider_better`), per the v1.10 amendment.
6. **The CC4 clean re-run.** In the Study `7e360411` (title "DoD cc4_resnet (clean, Stage 7)"),
   check:
   - the ledger shows `deviation.batch_norm.devices` as ASSUMED, with its reason;
   - no value was added by hand;
   - the target was confirmed by the operator, and the report says so.
7. **E9 (human effort)** cannot be measured from my runs. Your own use of the deployment, and your
   testers', is the first real data.
8. **The VM** (RUNBOOK "One-time VM setup"), then `make deploy tag=<sha>` and the restore drill on
   the VM: these finish the DoD items "public URL" and "backup/restore drill passes".

## Product UI overhaul (December 2026)

Check by eye, on the live site, at phone and desktop width:

- [ ] No internal code on the main screens (no L0–L3, STATED, "Stage", τ, policy numbers). Formal
      terms appear only under **Technical details**, in small grey text on the share page, and on Ops.
- [ ] Each verdict sentence agrees with its chart: the paper's value, our average, the range.
- [ ] "Our assumption" never appears next to a value the page also calls "From the paper".
- [ ] The CC1 seed count explains why we ran 5 repeats while the paper averaged 3.
- [ ] Every summary sentence and answer has a **p.** link that opens the right page; a sentence
      marked "Not verified" is never shown as fact.
- [ ] **Usage & cost** is closed until you open it; no run row shows a price.
- [ ] A cloud Lab run's "files aren't kept" note is grey text, not a red alert.
- [ ] **Continue with Google** (when configured): a new address without an invite is refused with
      the plain message; with an invite it signs you in; the header says "Google".
