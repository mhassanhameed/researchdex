# ADR 0018: Measure, don't block (C4 at L3 when a pilot shows it fits); user-selected scope

- **Status:** proposed (needs Hassan's sign-off before PR 1 merges)
- **Date:** 2026-12-15
- **Deciders:** Hassan (written brief of 14 Dec 2026: "after the L1 pilot, extrapolate L3 time
  and cost. Plan L3 if it fits the limits and budget, even for C4; use CPU if the pilot shows CPU
  fits"; "confirmed targets define the run scope")

## Context

Blueprint §10.3 said "C4 → L2 on proxies; L3 Blocked (hardware) until an external runner
exists". Tonight's measured pilots show that the CIFAR-10 ResNet-20 run, a C4 paper by its
class, takes about 17 minutes on one L4. A rule based on the class alone blocked a run that a
measurement shows fits.

## Decisions

1. A C4 experiment first runs an L1 pilot of its full configuration (on each candidate GPU, plus
   CPU). Its full length is projected from the measured throughput.
2. Its L3 runs go ahead only if both hold:
   - 2.5 × the projection fits one sandbox's 2 h limit;
   - the seeds' worst case fits the Study budget left.

   Otherwise they are cancelled with the measured basis. Then:
   - the declared L2 reduction runs, labelled as reduced (it never yields "reproduced" for an
     absolute target);
   - if there is no declared reduction, the plan records "Blocked (hardware)" with the basis.
3. Confirming a strict subset of the testable targets stores a generated run scope. The other
   targets are `not_run`, with the reason "not selected by the user". Policy 1.3's scoped class
   is shown with "within approved scope", and the whole-paper class is shown beside it.

## Open points (from the 15 Dec reviews; resolve before merging)

- A parameter the generated code neither declares nor reads is skipped by the planner without a
  label (science audit 1). Partly addressed: the plan now lists them at the approval gate
  (`1a6769b`). Still open: the Coder must say why it leaves each out, and the report must list
  them.
- Who set a USER_CONFIRMED value (the user, or a script with `--override`) is recorded only in
  the audit log. USER_CONFIRMED does not cap the class (science audit 2).
- A scope of only secondary targets: the policy version and the headline wording (science
  audit 3). Excluded primaries classify the whole paper as BLOCKED (audit 5).
- Measuring applies to whole-paper C4 Studies too. CC6 (ImageNet) must stay "plan only" (review
  1); check that its dataset makes the pilot refuse, or limit measuring.
- The L2 fallback is cancelled when every pilot fails (review 2). The budget check ignores other
  experiments' planned runs (review 4). Measured experiments are found by parsing the reason text
  (review 7).

## Consequences

Blueprint §10.3's C4 line now points here. Reports show the measured basis in the plan text.
