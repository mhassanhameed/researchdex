# Stage 7: real papers (v1.13): confirmed scores, diagnosis of the ASSUMED labels, v1.14 draft

21 Nov 2026. **The diagnosis and fix below are read-only.** No code in `backend/` was changed and
nothing was re-run. The causes were found by reading `app/spec/checks.py` and
`app/ingest/verify.py`. A scratch script (not committed) then applied the checker's own pure
functions (`value_in_quote`, `_is_about`, `_ADVISORY`, `unit_mismatch`) to the recorded
proposals' quotes. It printed only; it wrote no file and built no ledger.

## 1. v1.13 scores from Hassan's confirmed matches (result of record)

Hassan's confirmations of 21 Nov are in `eval/results/stage7/real_proposals.md` (last column).
They are recorded as his, unchanged. He corrected two rows:
- **R2 `system.boundary`:** matched, but the value is partial (no cell size L), so it is not a
  right value.
- **R3 `fig2.sizes`:** matched, value wrong.

Ruling: a partial value is not a right value. It applies to R1 `run.timesteps` (one of two times)
and to R2 `system.boundary`.

**Unconfirmed:** R4's "added by Hassan: §5.1/§5.2 equations" row (proposed "none") has an
empty confirmation cell. It counts only in the 49-row figure. As "none" it is a miss. It cannot
raise recall, because no STATED entry of R4 is left unmatched except the two §5.3 ICA entries.

Scored by `eval/stage7_real_confirmed.py`, which lists every confirmed match line by line. Output:
`eval/results/stage7/real_scores_v1_13.json`. The 95% intervals are Wilson.

| | R1 | R2 | R3 | R4 | **pooled** | v1 criterion |
|---|---|---|---|---|---|---|
| **Recall, 45 drafted STATED rows (headline)** | 0/7 | 0/13 | 2/10 | 1/15 | **3/45 = 6.7%** [2.3, 17.9] | ≥ 85%: **missed**, not supported |
| Recall, 45 + 4 added rows | 0/8 | 0/14 | 2/11 | 1/16 | **3/49 = 6.1%** [2.1, 16.5] | |
| **False-STATED** | 0/0 | 1/1 | 0/2 | 0/1 | **1/4 = 25%** [4.6, 69.9] | ≤ 2%: **missed** |
| E2 numeric targets exact (as written) | 1/3 | 2/3 | 0/1 | (none) | **3/7** | |

- **Hits (3):**
  - R3 `epidemic.update` = parallel;
  - R3 `analysis.starting_configurations` = 100;
  - R4 `optimization.batch_size_5_2` = 10.
- **False-STATED (1):** R2 `simulation.boundary_conditions` = "periodic", labelled STATED, for a
  row whose value is "periodic, square cell of size L".
- **Change from the "if all confirmed" figures in `real_proposals.md`:** those were 4/45 and 0/4.
  Hassan's partial-value ruling moves the boundary entry from a hit to a false-STATED.
- **Where the 45 STATED rows go:**

  | Outcome | Rows |
  |---|---|
  | STATED with the right value | 3 |
  | ASSUMED with the right value | 15 |
  | ASSUMED, no value | 3 |
  | Wrong value: R1 timesteps (ASSUMED), R3 sizes (ASSUMED), R2 boundary (STATED) | 3 |
  | No entry | 21 |

- **DERIVED rows (4):** all four have no entry (R1 `run.final_vertices`, R2 `fig2a.density`,
  R3 `network.mean_degree`, R4 `optimization.a, b`).
- **NOT STATED rows:** 8 of 11 have entries (9 entries), all labelled ASSUMED. 3 have none.

### Extracted entries that matched no row (listed for audit; not scored, v1.13 item 5)

| Paper | Entry | Label | Value |
|---|---|---|---|
| R1 | (none: all 7 entries matched a row) | | |
| R2 | `evaluation.eta_c_L_values` | ASSUMED | — |
| R2 | `simulation.random_seed` | ASSUMED | — |
| R3 | (none: all 10 entries matched a row) | | |
| R4 | `optimization.ica_artificial.batch_size` | **STATED** | 100 (p7, verified) |
| R4 | `optimization.ica_artificial.iterations` | **STATED** | 500000 (p7, verified) |
| R4 | `optimization.ica_artificial.sampling_threshold_alpha` | ASSUMED | 0.1 |
| R4 | `model.ica.prior_lambda` | ASSUMED | — |

**Rows proposed "none" and confirmed ✔:** no entry matches them. There are 21 STATED, 4 DERIVED,
3 NOT STATED and 4 added rows; each is listed with `"entries": []` in the JSON.

## 2. Diagnosis: why right values come out ASSUMED

**The model proposed STATED for every one of these entries.** The recordings are
`backend/tests/recordings/llm/{317f97e2,a7568241,f5d9f035,0ac998ce}…json`, and every non-empty
value in them is labelled STATED. **Code downgraded each one** in `_Checker.parameter`
(`app/spec/checks.py:188-225`). Nothing upgrades a label, so every ASSUMED with a value is a
downgrade.

**A correction to my earlier wording.** `real_proposals.md` said these entries had "a quote
verified on the right page". That is true, but for 7 of the 15 the verified quote does not contain
the value in a form the checker reads. The STATED rule requires the value to be inside the quote.

The 15 rows with the right value, by the branch that downgraded them:

| Cause (branch) | Rows | Code |
|---|---|---|
| **A. "value not tied to this parameter"**: the quote names the parameter by a **symbol**, and `name_terms` only knows the path's words | **7**: R1 `m0`=5, `m`=5; R2 `r`=1, `v`=0.03, `ρ`=0.4; R3 `m`=3, `δ`=1 | `checks.py:221`, `verify.py:328-372` |
| **A'.** Same branch: the word is there, but a binder rule rejects the number | **1**: R3 "at least 10 different realizations of the random networks" | `verify.py:25,353-356` |
| **B. "value not in its verified quote"**: number format | **1**: R4 "γ = .55" (a leading-dot decimal is not read as a number) | `verify.py:33,136` |
| **C. "value not in its verified quote"**: the model quoted a fragment that stops before the value | **2**: R4 "Results are aver-" (50 runs); R2 "statistical errors estimated" (5 runs) | `checks.py:223` |
| **D. "value not in its verified quote"**: the value is not printed as such (code is right) | **4**: R1 α = 1 from "π(k) ∼ k"; R2 "eta" for the printed η; R3 "half" for 0.5; R4 "0.01 to 0.0001" not in its quote | `checks.py:223` |

The 3 STATED rows that ended with **no value** are a fourth cause, **E**. The advisory regex
(`_ADVISORY`, `checks.py:55-58`) matched words that were not advice, and its branch **clears
the value** (`checks.py:216-218`):
- R2 `model.time_step` = 1: "the time unit, ∆t = 1 was the time interval **between**";
- R4 `simulation.mog.batch_size` = 1 and `simulation.mog.sweeps` = 10000: "size of 1 and using
  10000 **sweeps** through the whole". Here `sweep\w*` was meant for hyperparameter sweeps; this is
  a count of passes over the data.

### One traced example per paper

**R1 `model.m0` = 5. Quote p11: "using m0 = m = 5."**
1. The quote is verified and `value_in_quote(5, …)` is true.
2. `_is_about` calls `number_is_about(5, quote, name_terms("model.m0") = ["m0"])`.
3. "m0" is word 1. The next word "=" is a binder, so the number must come after it.
4. The nearest number after it is "5." at word 5: distance 4, but `_NAME_WINDOW` is 3.
5. Result: not tied, so the code takes branch `checks.py:221`.

For `model.m`, `name_terms` drops single-letter parts (`len(part) > 1`, `verify.py:369`), so its
term list is **empty** and no quote can ever tie it. **Cause:** a chained `m0 = m =` binding, and
symbols of one letter. Both are the normal way physics papers name parameters.

**R2 `model.interaction_radius_r` = 1. Quote p3: "measure distances (r = 1) while …"**
- `name_terms` gives `["interaction", "radius"]`; "r" is dropped (one letter). Neither word is in
  the quote, so the code takes branch `:221`.
- `model.speed_v` ("We used v = 0.03 …") fails the same way.
- `simulation.density_rho` ("ρ = 0.4") fails because the term is the Latin word "rho" and
  the page has the Greek letter "ρ".

**Cause:** symbols are dropped, and Greek letter names are not mapped to the letters.

**R3 `model.recovery_rate_delta` = 1. Quote p3: "Without lack of generality, we can set δ = 1."**
- The terms are `["recovery", "rate", "delta"]` and none is in the quote, so the code takes
  branch `:221` (same cause as R2).
- `evaluation.network_realizations` = 10 is the second example. Quote: "at least 10 different
  realizations of the random networks".
  1. "realizations" is followed by "of", which is in `_BINDERS`, so only numbers after it count.
  2. The 10 comes before it.
  3. "networks" is 8 words from the 10.

  **Cause:** the binder rule assumes "size of 64" word order.

**R4 `optimization.mog.gamma` = 0.55. Quote p5: "γ = .55 and a and b are set such that ϵt
decreases"**
- `numbers_in("γ = .55 …")` returns `[]` (checked). The pattern needs a digit before the decimal
  point.
- So `value_in_quote` is false and the code takes branch `:223`.
- The same paper has examples of causes E (`simulation.mog.sweeps`, "sweeps") and C
  (`evaluation.logreg.runs`, quote "Results are aver-").

**Common root:** the tie and advisory checks (`number_is_about`, `_ADVISORY`) were built and
tuned on ML papers, which write "batch size of 64" and "learning rate 0.001". The real papers
write `m = 3`, `δ = 1`, `γ = .55` and "10000 sweeps". There were 21 STATED proposals with the right value on these papers:
- 3 stayed STATED;
- 4 were downgraded correctly (cause D);
- **14 were downgraded or had their value cleared wrongly** (A 7, A' 1, B 1, C 2, E 3). They never wrongly *kept* a STATED value
here. The one false-STATED (boundary) passed every check: the value "periodic" is in its quote,
and it is partial, which no check can see.

**Checked by code on recorded quotes:**
- Every branch above was checked by applying the checker's functions to the recorded quotes.
- For 8 entries (the automatic matches, plus `model.time_step`), `real_extraction.json` keeps no
  verified quote text, so the model's own quote was used. The page text can differ slightly
  (case, hyphens).
- The v1.14 replay settles these 8 entries.

## 3. Proposed fix (not implemented)

**F1. Symbols bind by "=" (causes A, A').**
- **Rule.** Besides the path's words, `_is_about` also accepts symbol terms. A symbol term is any
  path part of 1–2 characters (`v`, `r`, `m`, `m0`), or a Greek letter name mapped to its letter
  (`rho` → ρ, `delta` → δ, `gamma` → γ, `eta` → η, `alpha` → α, and so on).
- **Only by "=".** A symbol term ties a number only when it is bound to it by "=", allowing a
  chain of symbols: `m0 = m = 5`, `(r = 1)`, `δ = 1`. There is no window and no word order.
- **Two values for one symbol.** If the same symbol is bound to two different values in the
  quote, the number is not tied.
- **A' (binder rule).** When a binder after the name finds no number within the window, fall back
  to the nearest number before the name, within the window.

**F2. Advisory words in context (cause E).**
- `between` counts only as "between <number> and <number>".
- `sweep\w*` does not count right after a number ("10000 sweeps").
- No other word changes.

**F3. Leading-dot decimals (cause B).**
- `_NUMBER` reads ".55" as 0.55 when it follows a space, "=", "(" or the start of the text.
- It never reads it after a digit, so "3.5" and "Fig. 3.5" do not change.
- "200, 000" (a thousands separator with a space) is **not** changed: "1, 000" is
  indistinguishable from a list.

**F4. Quote completion for parameters (cause C).**
- When no verified quote contains the value, extend each quote to its sentence end, from the page
  only. This uses the existing `_Checker.completed()`, which targets already use
  (`checks.py:337`). Then check again.
- The model's text is never used.
- Whether the extended sentence holds "50" or "5" is not known until replay.

**Not fixed (D):**
- implicit values (π(k) ∼ k → α = 1);
- paraphrases (eta for η);
- number words ("half");
- a range not in its quote.

ASSUMED is the correct label under the rule that the value is inside the quote.

**Tests (written first, each fails on the current code):**
- The 15 traced quotes as positive cases (F1–F4).
- Negative cases:
  - another symbol's value (`n = 3` for `model.m`);
  - the same symbol with two values;
  - "between 0.1 and 1" still advisory;
  - "sweep over 3 values" still advisory;
  - a digit before ".5";
  - a completed sentence without the value stays ASSUMED.

**Upper bound (a prediction, not a result).**
- If every targeted row moved to STATED, the count would be:
  - 3 existing hits;
  - 8 from F1;
  - 1 from F3;
  - at most 2 from F4;
  - at most 3 from F2 (the cleared values come back, and must then pass the tie check).
- That is **at most 17/45 (38%)**. v1's 85% stays far away.
- **The larger gap is the 21 STATED rows with no entry at all.** That is extraction coverage, not
  labelling, and these fixes do not touch it.
- **Risk:** F1 widens what counts as tied, so false-STATED can rise. v1.14 measures this on the
  SynthPapers too.

## 4. EVALUATION_PLAN v1.14: draft (Hassan to approve before anything runs)

- **v1.14 (draft, 21 Nov 2026, Stage 7): the real-paper E1/E2 after fixes decided after seeing
  the v1.13 results.** No v1 criterion, margin or threshold changes.
  1. **Disclosure.** Both changes were chosen **after** seeing v1.13's results:
     - the E2 rounding-σ ruling (Hassan, 21 Nov);
     - the label-check fixes F1–F4 (this diagnosis).

     They are not pre-registered. **v1.13 stays the result of record, exactly as committed:**
     - recall 3/45 [2.3, 17.9]% (3/49);
     - false-STATED 1/4 [4.6, 69.9]%;
     - E2 3/7.

     v1.14 is reported next to v1.13, labelled "post-hoc, fixes chosen on these four papers", and
     never replaces it.
  2. **E2 scorer fix.** A rounding σ that code assigned, on a target where the paper prints no ±,
     counts as "no ±" (`eval/stage7_real_score.py`). Both numbers are reported: 3/7 as written,
     and the fixed figure (expected 5/7: R1 γ = 3 and R3 λc = 0).
  3. **Extraction-check fixes F1–F4** in `app/spec/checks.py` and `app/ingest/verify.py`, as in
     §3 of `docs/history/stage-7-real-diagnosis.md`. The tests are written first, and each fails on
     the current code. The extraction instructions and schema are **not** changed, so the
     recorded requests replay byte for byte.
  4. **Re-measure ($0, no model call).**
     - **Real papers.** Replay the same four recordings (`msgbatch_01QcaBCrfu6XQ75PxJUQZxun`)
       through the fixed `check_proposal` with `eval/stage7_real_score.py`, then score with
       `eval/stage7_real_confirmed.py`.
     - **Real-paper matches.**
       - Hassan's 21 Nov matches carry over by entry path.
       - An entry whose value changes (F2 restores values) keeps its match, and its value is
         re-checked against the row.
       - Any match that is new or different goes back to Hassan before it counts.
     - **Side effects.** Replay the v1.10/v1.11 SynthPaper extractions and report E1 recall and
       false-STATED next to v1.10 and v1.11. A rise in false-STATED there is reported as a cost
       of the fix.
     - **Recorded-response tests.** Any recorded-response test whose expected ledger changes is
       listed with the reason.
  5. **Reporting.**
     - Per paper and pooled, with 95% Wilson intervals.
     - v1.13 and v1.14 side by side, with every changed entry listed (old label, new label,
       which fix).
     - The real papers are never pooled with the SynthPapers.
  6. **Independence.** The four real papers are now the development set for these rules, so
     v1.14 is **not** independent evidence of real-paper recall. A held-out measure needs papers
     these fixes were not designed on; that is a separate version, decided by Hassan.
  7. **Stop rules.**
     - One replay. No new batch, no re-prompt, and no change to the matches to move a score.
     - An error found in the v1.14 scoring code after seeing its results goes to v1.15, and both
       numbers are reported.
  8. **Not in this version.**
     - Extraction coverage (the 21 rows with no entry).
     - Prompt changes.
     - Number words and paraphrases (cause D).
     - The partial-value case (R2 boundary).

## 5. v1.14 results (post-hoc, fixes chosen on these four papers; v1.13 stays of record)

Approved 21 Nov; plan committed `2319548`, fixes `ffadc00` (tests fail without each fix:
mutation-checked, 7/2/3/3/1 tests fail when F1/A'/F2/F3/F4 is removed), then one replay ($0, no
model call). Files: `real_extraction_v1_14.json`, `real_scores_v1_14.json`,
`synth_extraction_posthoc_v1_14.json` (each written once, exclusive create).

| | v1.13 (of record) | **v1.14 post-hoc** | v1 criterion |
|---|---|---|---|
| Recall, 45 rows | 3/45 = 6.7% [2.3, 17.9] | **16/45 = 35.6% [23.2, 50.2]** | ≥ 85%: missed |
| Recall, 49 rows | 3/49 | 16/49 = 32.7% [21.2, 46.6] | |
| False-STATED | 1/4 = 25% [4.6, 69.9] | **1/17 = 5.9% [1.0, 27.0]** | ≤ 2%: missed |
| E2 numeric targets | 3/7 | **5/7** (rounding σ = "no ±"); 3/7 as written | |
| Per paper recall R1/R2/R3/R4 | 0/7, 0/13, 2/10, 1/15 | 2/7, 4/13, 5/10, 5/15 | |
| SynthPaper E1 (side effect) | v1.11: recall 78/84, false-STATED 0/78 | **identical** (every paper's scores equal) | |

- **13 entries moved ASSUMED → STATED on scored rows**, all with the right value: R1 `m0`, `m`;
  R2 `v`, `r`, `Δt`, `ρ`; R3 `m`, `δ`, realizations; R4 batch 1, sweeps 10000, γ .55, runs 50.
  Three of them (R2 `time_step`, R4 batch, sweeps) had their value cleared in v1.13; code re-checked
  the restored values against the rows (v1.14 item 4). No new or different match was needed.
- **One unscored entry also moved:** R4 §5.3 `sampling_threshold_alpha` = 0.1 ("at α = 0.1 was
  met"), now STATED; no row (listed, not scored).
- **Still ASSUMED with the right value (5):** cause D (4: α from π(k)∼k, η paraphrase, "half",
  the step range) and R2's 5 runs (the completed sentence still lacks the 5).
- **The false-STATED is unchanged:** R2 boundary "periodic" without the cell size.
- **Not independent evidence:** the rules were designed on these papers. Recall stays far below
  85%; the 21 STATED rows with no entry are untouched.
