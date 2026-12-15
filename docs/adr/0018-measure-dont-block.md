# ADR 0018: Measure, don't block (C4 at L3 when a pilot shows it fits); user-selected scope

- **Status:** accepted 15 Dec 2026 with open points (listed below)
- **Date:** 2026-12-15
- **Deciders:** Hassan (accepted with the open points disclosed, 15 Dec 2026; written brief of 14 Dec 2026: "after the L1 pilot, extrapolate L3 time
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
3. Confirming targets while leaving out at least one testable primary target stores a generated
   run scope. The form ticks every testable primary by default, so keeping the default is not a
   selection. The other targets are `not_run`, with the reason "not selected by the user".
   Policy 1.3's scoped class is shown with "within approved scope", and the whole-paper class
   is shown beside it.

## Open points (accepted, disclosed; from the 15 Dec reviews and the 14-15 Dec runs)

Disclosed in the README's limitations (section 8):

- **Unread parameters are not labelled in the report.** The plan lists them at the approval
  gate (`1a6769b`), but the report does not, and the Coder does not say why it left each out.
- **USER_CONFIRMED does not cap the class.** The verdict rules cap ASSUMED, DEFAULTED and
  INFERRED values only; who set a USER_CONFIRMED value is recorded in the audit log only.
- **ResNet-20 is not extracted.** Extraction of arXiv 1512.03385 lists ResNet-110 (CIFAR-10) and
  the ImageNet results. *Closed later on 15 Dec:* the UI has an "Add a result" form.
- **The Modal cap reserves each run at its worst case** (its time limit at the hardware rate), so
  a cap can refuse runs whose actual cost would fit; a refused run blocks the Study.
- **Adam's targets map ambiguously to experiments.** A target text that names optimisers also
  matches the other dataset's experiments, so the verdict is undetermined (INCONCLUSIVE).
  *Changed later on 15 Dec (verdict policy 1.4):* only the experiments the Coder links to a target
  are candidates, and the text is checked against them. Adam's claims compare three experiments,
  which an ordering test of two cannot decide, so they stay undetermined.

Further review points (not in the README):

- A scope of only secondary targets: the policy version and the headline wording (science
  audit 3). Excluded primaries classify the whole paper as BLOCKED (audit 5).
- Measuring applies to whole-paper C4 Studies too. CC6 (ImageNet) must stay "plan only" (review
  1); check that its dataset makes the pilot refuse, or limit measuring.
- The L2 fallback is cancelled when every pilot fails (review 2). The budget check ignores other
  experiments' planned runs (review 4). Measured experiments are found by parsing the reason text
  (review 7).

## Consequences

Blueprint §10.3's C4 line now points here. Reports show the measured basis in the plan text.
