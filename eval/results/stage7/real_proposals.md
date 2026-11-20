# Real papers (EVALUATION\_PLAN v1.13): proposed matches, for Hassan to confirm

Batch `msgbatch\\\_01QcaBCrfu6XQ75PxJUQZxun` (20 Nov; one round, 4 requests, $0.2724). Scored by
`eval/stage7\\\_real\\\_score.py` (`ad5333f`, committed before the batch was sent). Raw output:
`real\\\_extraction.json`. **Nothing here is a result until you confirm it.**

**How to confirm:** in the last column write **✔** (the proposal is right), or the right match /
"none". A proposal covers the match only; the label is what the system gave and is not changed.
"Right value?" is my reading; correct it if you disagree.

## 1\. Automatic part (numeric rows; no confirmation needed)

|Paper|numeric STATED rows|matched with a quote on the right page|of which labelled STATED|
|-|-|-|-|
|R1 ba1999|5|0 (2 ambiguous: below)|0|
|R2 vicsek1995|6|3 (+2 ambiguous: below)|0|
|R3 ps2001|6|5|1 (`analysis.starting\\\_configurations` 100)|
|R4 sgld2011|10|3 (+2 ambiguous: below)|0|
|**total**|**27**|**11**|**1**|

E2 numeric targets, as the scorer was written: **3 of 7 exact** (R1 γ = 2.9 ± 0.1; R2 β = 0.45
± 0.07, δ = 0.35 ± 0.06).

* Dropped by code ("no quote could be verified"): R1 k\_i slope 0.5, R2 η\_c(∞) 2.9 ± 0.05.
* **Value right, scored not exact:** R1 γ = 3 and R3 λc = 0. Code gave each a *rounding* σ of 0.5
(not a printed ±), and the scorer treats any σ on a target without a printed ± as a mismatch.

  * Whether a rounding σ should count as "no ±" is **your call**.
  * If it should, the scorer has an error found after seeing results. Per v1.13 item 8 the fix
goes in a new version, with both numbers reported: 3/7 as written, 5/7 fixed.

## 2\. Proposed matches

Label column = the system's label. NS = a NOT STATED row; for it, the right outcome is any
label except STATED.

### R1 Barabási \& Albert 1999

|Row (your ✔ label)|Proposed entry|Label|Value|Quote|Right value?|Your confirmation|
|-|-|-|-|-|-|-|
|`model.initial\\\_vertices` (STATED, 5)|`model.m0`|ASSUMED|5|p11 "using m0 = m = 5"|yes|✔|
|`model.edges\\\_per\\\_new\\\_vertex` (STATED, 5)|`model.m`|ASSUMED|5|p11 same|yes|✔|
|`model.attachment\\\_probability` (STATED)|`model.preferential\\\_attachment\\\_exponent\\\_alpha`|ASSUMED|1.0|p7 "we assumed linear preferential attachment, that is π(k) ∼ k"|yes (linear)|✔|
|`run.timesteps` (STATED, 150,000 and 200,000)|`simulation.timesteps`|ASSUMED|200000|p11 "t = 150, 000 (o) and t = 200, 000"|no (one of two)|✔|
|`model\\\_a.m0\\\_and\\\_m` (STATED)|none|||||✔|
|`model\\\_a.attachment\\\_probability` (STATED)|none|||||✔|
|`fig2c.vertex\\\_birth\\\_times` (STATED)|none|||||✔|
|`run.final\\\_vertices` (DERIVED)|none|||||✔|
|`model.initial\\\_edges` (NS)|`model.initial\\\_graph\\\_edges`|ASSUMED|—|—|correctly not STATED|✔|
|`run.seeds` (NS)|`evaluation.seeds`|ASSUMED|—|—|correctly not STATED|✔|
|`analysis.gamma\\\_fit\\\_method` (NS)|`evaluation.fit\\\_method`|ASSUMED|—|—|correctly not STATED|✔|
|added by Hassan: Model B|none|||||✔|

### R2 Vicsek et al. 1995

|Row|Proposed entry|Label|Value|Quote|Right value?|Your confirmation|
|-|-|-|-|-|-|-|
|`model.interaction\\\_radius` (STATED, 1)|`model.interaction\\\_radius\\\_r`|ASSUMED|1|p3 "(r = 1) … ∆t = 1"|yes|✔|
|`model.time\\\_step` (STATED, 1)|`model.time\\\_step`|ASSUMED|— (no value)|p3 same|no (no value)|✔|
|`model.noise` (STATED)|`model.noise\\\_distribution`|ASSUMED|"uniform on \[-eta/2, eta/2]"|p4|yes|✔|
|`model.alignment` (STATED)|none|||||✔|
|`model.update` (STATED)|none|||||✔|
|`system.boundary` (STATED, periodic, square cell L)|`simulation.boundary\\\_conditions`|**STATED**|"periodic"|p3 "with periodic boundary conditions."|**yes for the boundary; the square cell of size L is not in the value**. I propose it counts|✔ match; value partial (no cell size L) → not a right value|
|`system.initial\\\_conditions` (STATED)|none|||||✔|
|`fig2a.sizes` (STATED)|none|||||✔|
|`fig2a.density` (DERIVED)|none|||||✔|
|`fig2b.cell\\\_size` (STATED, 20)|none|||||✔|
|`fig3b.noise\\\_and\\\_size` (STATED)|none|||||✔|
|`run.steps` / averaging window (NS)|`simulation.num\\\_timesteps` and `evaluation.averaging\\\_window`|ASSUMED|—|—|correctly not STATED|✔|
|`fig2a.eta\\\_grid`, `fig2b.rho\\\_grid` (NS)|none (`evaluation.eta\\\_c\\\_L\\\_values` is the sizes for η\_c, not the grid)|||||✔|
|added by Hassan: update equations|none|||||✔|

No row: `simulation.random\\\_seed` (ASSUMED, no value), `evaluation.eta\\\_c\\\_L\\\_values` (ASSUMED, no
value). Not scored.

### R3 Pastor-Satorras \& Vespignani 2001

|Row|Proposed entry|Label|Value|Quote|Right value?|Your confirmation|
|-|-|-|-|-|-|-|
|`network.model` (STATED)|none|||||✔|
|`network.initial\\\_nodes` (NS value)|`model.m0`|ASSUMED|—|—|correctly not STATED|✔|
|`network.mean\\\_degree` (DERIVED)|none|||||✔|
|`epidemic.update` (STATED, parallel)|`simulation.update\\\_scheme`|**STATED**|"parallel"|p5 "iterate the rules of the sis model with parallel updating."|yes|✔|
|`fig2.sizes` (STATED)|`simulation.N`|ASSUMED|"1e3 to 8.5e6"|none|no (a range, from 10³)|✔ match; value wrong (a range from 10³, no quote)|
|`fig3a.lambda` / sizes (STATED)|none|||||✔|
|`fig3b.lambda\\\_and\\\_size` (STATED)|none|||||✔|
|`run.transient\\\_steps` / window (NS)|`simulation.steady\\\_state\\\_time\\\_steps`|ASSUMED|—|—|correctly not STATED|✔|
|`fig2.lambda\\\_grid` (NS)|`simulation.lambda\\\_values`|ASSUMED|—|—|correctly not STATED|✔|
|added by Hassan: λ = ν/δ; P(k)|none|||||✔|

### R4 Welling \& Teh 2011

|Row|Proposed entry|Label|Value|Quote|Right value?|Your confirmation|
|-|-|-|-|-|-|-|
|`model.prior\\\_var\\\_theta1` (STATED, 10)|none (`dataset.logreg.batch\\\_size` = 10 fits the number; its quote is about batch sizes)|||||✔|
|`model.prior\\\_var\\\_theta2`, `model.likelihood\\\_var`, `data.n\\\_points`, `data.true\\\_theta` (STATED)|none|||||✔|
|`optimization.batch\\\_size` §5.1 (STATED, 1)|`simulation.mog.batch\\\_size`|ASSUMED|— (no value)|p5 "size of 1 and using 10000 sweeps through the whole"|no (no value)|✔|
|`optimization.sweeps` (STATED, 10,000)|`simulation.mog.sweeps`|ASSUMED|— (no value)|p5 same|no (no value)|✔|
|`optimization.step\\\_size\\\_schedule` (STATED)|none|||||✔|
|`optimization.a`, `b` (DERIVED)|none|||||✔|
|`optimization.initial\\\_theta`, `run.seeds` §5.1 (NS)|none|||||✔|
|`model.prior` §5.2, `data.dataset`, `data.split` (STATED)|none|||||✔|
|`optimization.batch\\\_size` §5.2 (STATED, 10)|`dataset.logreg.batch\\\_size`|**STATED**|10|p5 "we used batch sizes of 10"|yes|✔|
|`optimization.step\\\_sizes` §5.2 (NS)|`optimization.logreg.step\\\_schedule`|ASSUMED|—|—|correctly not STATED|✔|
|added by Hassan: §5.1/§5.2 equations|none|||||✔ (Hassan, 21 Nov, by message)|

No row (§5.3 ICA, which the draft left out): `optimization.ica\\\_artificial.batch\\\_size` **STATED**
100 (p7), `optimization.ica\\\_artificial.iterations` **STATED** 500,000 (p7). Both are verified
quotes. They are listed and not scored (v1.13 item 5). Also no row:
`optimization.ica\\\_artificial.sampling\\\_threshold\\\_alpha` ASSUMED 0.1, `model.ica.prior\\\_lambda`
ASSUMED.

## 3\. What it comes to if every proposal above is confirmed (not a result yet)

* **Recall (headline, 45 drafted STATED rows): 4 / 45 = 8.9%** (95% Wilson 3.5–20.7%). With
your 4 added rows, 4 / 49. v1 criterion ≥ 85%: **missed**.
* **False-STATED: 0 / 4** (Wilson 0–49%). v1 criterion ≤ 2%: met at the point estimate; not
supported. Every NS row that has an entry (8 rows, 9 entries) got a non-STATED label.
* **What drives the recall:**

  * 15 drafted STATED rows have an entry with the right value and a quote verified on the right
page, but the label is ASSUMED, not STATED (10 automatic, 5 proposed).
  * 3 more have the entry and the quote but no value; 2 have an ASSUMED entry with a wrong value.
  * 21 have no entry at all, e.g. most of R4 §5.1 and all of Fig. 2/3's sizes.
  * Why the labels come out ASSUMED is a diagnosis for after your confirmation. Per v1.13
item 8, nothing is re-run to change a score.
