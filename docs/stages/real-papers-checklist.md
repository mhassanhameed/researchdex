# Real papers for E1 (and E5/E7 where they fit): proposals and draft ledgers

**Decision D-S7-2 (17 Nov):** 4–5 real papers. I draft, **you confirm**; only labels you confirm
count as ground truth. Nothing here has been sent to the model yet: no extraction has run on these
papers, so the drafts below are written from the PDF text alone, before any system output exists.

**How to check (about 15–20 minutes per paper):** open the PDF at the page given, find the
quote, and mark each row **✔** (correct as drafted), **✘** (wrong: write the right value or
label), or **?** (unsure: it will not be scored). Also tick "nothing stated is missing" when you
have read the method section and found no stated setting I left out. A row counts only when you
mark it ✔ or correct it.

**Labels in the drafts** (blueprint §4.3): **STATED** = the paper gives the value (quote below);
**DERIVED** = it follows from stated values by arithmetic (formula given); **NOT STATED** = the
paper does not give it, so a correct extraction must *not* label it STATED (it would be ASSUMED or
DEFAULTED). E1 scores recall on the STATED rows and false-STATED on everything.

**Where the PDFs are:** `library/cache/real/` (git-ignored; the papers are not ours to
redistribute). Re-fetch from the URL and check the sha256.

| # | Paper | Field | Source (free) | Pages | Why it fits |
|---|---|---|---|---|---|
| R1 | Barabási & Albert 1999, *Emergence of scaling in random networks* (Science 286, 509) | Network science | arXiv [cond-mat/9910332](https://arxiv.org/abs/cond-mat/9910332) v1 | 11 | Model fully described in two paragraphs; one CPU run of 200,000 steps; numeric target γ = 2.9 ± 0.1; unstated: seeds, initial wiring, fit method |
| R2 | Vicsek et al. 1995, *Novel type of phase transition in a system of self-driven particles* (PRL 75, 1226) | Statistical physics (collective motion) | arXiv [cond-mat/0611743](https://arxiv.org/abs/cond-mat/0611743) v1 | 21 (double-spaced) | Every model constant stated; N up to 10,000 on CPU (smaller sizes are seconds); numeric targets β, δ, ηc; unstated: run length and averaging window |
| R3 | Pastor-Satorras & Vespignani 2001, *Epidemic spreading in scale-free networks* (PRL 86, 3200) | Epidemiology on networks | arXiv [cond-mat/0010317](https://arxiv.org/abs/cond-mat/0010317) v1 | 13 | SIS on a BA network; m = 3 and the protocol stated; the paper's largest N = 8.5 × 10⁶ would be REDUCED, smaller N runs on CPU; unstated: m0, the per-step infection rule's time step, transient length |
| R4 | Welling & Teh 2011, *Bayesian learning via stochastic gradient Langevin dynamics* (ICML 2011) | Bayesian machine learning | Author copy, [stats.ox.ac.uk](https://www.stats.ox.ac.uk/~teh/research/compstats/WelTeh2011a.pdf) (the ICML page served HTML to a script) | 8 | §5.1 fully stated and runs in seconds; §5.2's step sizes are **not stated** (a genuine unknown for E5) |

| File | sha256 |
|---|---|
| `ba1999.pdf` | `ed152b0a089b3de4a0534f2ec60c8e4335105297acbbe9e8d1e45581dc1ba535` |
| `vicsek1995.pdf` | `39c2bdc4f073b85c137b487bf69dbf21b843d6b07d32c722cda85817ca755bd5` |
| `ps2001.pdf` | `18db063e917e12b6cef03b03289b55a698570a4108f9d6b1f4c9c6b270edf96c` |
| `sgld2011.pdf` | `c8e3ad641240508633dd78151b2c7558817cd6c31c2275cb8b6f8366cb2665c4` |

**Not included, and why.**
- **Lorenz 1963** (atmospheric physics) and **Kermack & McKendrick 1927** (classical epidemiology)
  were my first choices for variety. Their publishers' pages refused a scripted download (AMS
  served HTML; the Royal Society served a bot check). If you download either by hand from the
  publisher, I can add it as R5. I did not use unofficial copies.
- **Izhikevich 2003** (neuroscience) is free on the author's site but not open access (IEEE).
- **Overlap to know about:** R3 runs on R1's network model, so these two are not independent
  fields; they are independent extraction tasks (different papers, different settings).

Page numbers are the PDF's own page index (page 1 = first page of the file).

**Marks (20 Nov 2026):** every entry in the "Your mark" columns, the "Nothing missing" answers and the rows labelled "added by Hassan" are Hassan's own, read from the PDFs; recorded exactly as given.

---

## R1 Barabási & Albert 1999 (arXiv cond-mat/9910332v1)

**Experiment for a Study:** the scale-free model (Fig. 2A); optional Model A (Fig. 2B) and the
k_i(t) check (Fig. 2C). Real-network panels (Fig. 1) use data we do not have: out of scope.

| Path (draft) | Value | Draft label | Quote | Page | Your mark |
|---|---|---|---|---|---|
| `model.initial_vertices` (m0) | 5 | STATED | "as obtained from the model (see text), using m0 = m = 5" | 11 | ✔ (Hassan) |
| `model.edges_per_new_vertex` (m) | 5 | STATED | same quote | 11 | ✔ (Hassan) |
| `model.attachment_probability` | Π(k_i) = k_i / Σ_j k_j (linear preferential) | STATED | "Π(ki) = ki/ P j kj" | 5 | ✔ (Hassan) |
| `run.timesteps` | 150,000 and 200,000 | STATED | "The power-law connectivity distribution at t = 150, 000 (o) and t = 200, 000 (✷)" | 11 | ✔ (Hassan) |
| `model_a.m0_and_m` | m0 = m ∈ {1, 3, 5, 7} | STATED | "in the case of m0 = m = 1 (o), m0 = m = 3 (✷), m0 = m = 5 (✸) and m0 = m = 7" | 11 | ✔ (Hassan) |
| `model_a.attachment_probability` | 1/(m0 + t − 1) (uniform) | STATED | "Π(k) = const = 1/(m0 + t −1)" | 6 | ✔ (Hassan) |
| `fig2c.vertex_birth_times` | t1 = 5, t2 = 95 | STATED | "two vertices added to the system at t1 = 5 and t2 = 95" | 11 | ✔ (Hassan) |
| `run.final_vertices` | t + m0 | DERIVED | "After t timesteps the model leads to a random network with t + m0 vertices and mt edges" | 5 | ✔ (Hassan) |
| `model.initial_edges` (how the m0 starting vertices are wired) | — | NOT STATED | (Π is undefined if they have no edges) | — | ✔ (Hassan) |
| `run.seeds` / number of realisations | — | NOT STATED | | — | ✔ (Hassan) |
| `analysis.gamma_fit_method` (fit range, binning) | — | NOT STATED | | — | ✔ (Hassan) |
| (added by Hassan: MISSING) | Model B: starts with N vertices and 0 edges; at each timestep randomly picks a vertex and connects it to i with probability Π(k_i) = k_i / Σ_j k_j; reaches all connected after T ≃ N^2 timesteps | added by Hassan | — | — (not given) | added by Hassan |

**Targets (E2 and a Study):**

| Target | Value | Quote | Page | Your mark |
|---|---|---|---|---|
| γ of the model | 2.9 ± 0.1 | "following a power-law with an exponent γmodel = 2.9±0.1 (Fig. 2A)" | 5 | ✔ (Hassan) |
| Analytic γ | 3 | "P(k) = 2m2 k3 , giving γ = 3, independent of m" | 7 | ✔ (Hassan) |
| k_i(t) slope | 0.5 | "The dashed line has slope 0.5" | 11 | ✔ (Hassan) |

- [ ] Nothing stated is missing from the table above. **Hassan: no** (see the row added by Hassan).

---

## R2 Vicsek et al. 1995 (arXiv cond-mat/0611743v1)

**Experiment for a Study:** v_a versus η at fixed density (Fig. 2a) and versus ρ at fixed η
(Fig. 2b); exponents (Fig. 3). Sizes up to N = 400 run in seconds; N = 4,000 and 10,000 are
minutes on CPU.

| Path (draft) | Value | Draft label | Quote | Page | Your mark |
|---|---|---|---|---|---|
| `model.interaction_radius` (r) | 1 | STATED | "We used the interaction radius r as unit to measure distances (r = 1)" | 3 | ✔ (Hassan) |
| `model.time_step` (Δt) | 1 | STATED | "the time unit, ∆t = 1 was the time interval between two updating" | 3–4 | ✔ (Hassan) |
| `model.speed` (v) | 0.03 | STATED | "All of our results shown in Figs. 1-3 were obtained from simulations in which v was set to be equal to 0.03." | 11 (also 4–5) | ✔ (Hassan) |
| `model.noise` (Δθ) | uniform on [−η/2, η/2] | STATED | "∆θ is a random number chosen with a unifom probability from the interval [−η/2, η/2]" | 4 | ✔ (Hassan) |
| `model.alignment` | mean direction of neighbours within r, including the particle itself | STATED | "the average direction of the velocities of particles (including particle i) being within a circle of radius r" | 4 | ✔ (Hassan) |
| `model.update` | simultaneous (synchronous) | STATED | "The velocities {vi} of the particles were determined simultaneously at each time step" | 4 | ✔ (Hassan) |
| `system.boundary` | periodic, square cell of size L | STATED | "a square shaped cell of linear size L with periodic boundary conditions" | 3 | ✔ (Hassan) |
| `system.initial_conditions` | uniform random positions and directions | STATED | "at time t = 0 N particles were randomly distributed in the cell and ii) had the same absolute velocity v and iii) randomly distributed directions θ" | 4 | ✔ (Hassan) |
| `fig2a.sizes` (N, L) | (40, 3.1), (100, 5), (400, 10), (4000, 31.6), (10000, 50) | STATED | "N = 40, L = 3.1; + - N = 100, L = 5; × - N = 400, L = 10; △- N = 4000, L = 31.6. ♦- N = 10000, L = 50" | 11 | ✔ (Hassan) |
| `fig2a.density` (ρ = N/L²) | 4 (4.16 for N = 40) | DERIVED | from the sizes above and "ρ = N/L2" (p. 4) | 4, 11 | ✔ (Hassan) |
| `fig2b.cell_size` | L = 20 | STATED | "In Fig. 2b (for L = 20)" | 11 | ✔ (Hassan) |
| `fig3b.noise_and_size` | η = 2.0, L = 20 | STATED | "b) is for L = 20 and η = 2.0" | 11 | ✔ (Hassan) |
| `fig3a.density` | ρ = 0.4 | STATED | "a) is for ρ = 0.4" | 11 | ✔ (Hassan) |
| `analysis.runs_near_transition` | 5 (for N = 4,000 and 10,000) | STATED | "the statistical errors estimated from 5 runs with diﬀerent initial conditions" | 6 | ✔ (Hassan) |
| `run.steps` / transient / averaging window | — | NOT STATED | | — | ✔ (Hassan) |
| `fig2a.eta_grid`, `fig2b.rho_grid` | — | NOT STATED (only readable from the figure) | | — | ✔ (Hassan) |
| (added by Hassan: MISSING) | Position update equation x_i(t+1) = x_i(t) + v_i(t)Δt (Eq. 1, p. 4) and angle update equation θ(t+1) = <θ(t)>_r + Δθ (Eq. 2, p. 4). | added by Hassan | — | 4 | added by Hassan |

**Targets:**

| Target | Value | Quote | Page | Your mark |
|---|---|---|---|---|
| β | 0.45 ± 0.07 | "we obtained β = 0.45 ±0.07 and δ = 0.35 ±0.06" | 7 | ✔ (Hassan) |
| δ | 0.35 ± 0.06 | same quote | 7 | ✔ (Hassan) |
| η_c(∞) at ρ = 0.4 | 2.9 ± 0.05 | "ηc(∞) = 2.9 ± 0.05 for ρ = 0.4" | 7 | ✔ (Hassan) |

**Please look at:** Fig. 2a's sizes give ρ = 4, while Fig. 3a and the η_c(∞) result say ρ = 0.4.
This may be a typo in one of them (the published PRL may differ from this arXiv text). I have
drafted both as written; tell me which you read as right, or mark both "?".

**Hassan (20 Nov):** Both are accurately extracted as written in the arXiv text (Fig. 2a's N,L sizes yield ρ=4, while Fig. 3a caption and p. 7 explicitly state ρ=0.4; also Fig. 2b's fixed noise η is not stated in the caption).

- [ ] Nothing stated is missing from the table above. **Hassan: no** (see the row added by Hassan).

---

## R3 Pastor-Satorras & Vespignani 2001 (arXiv cond-mat/0010317v1)

**Experiment for a Study:** steady-state prevalence ρ versus 1/λ (Fig. 2) at N = 10⁵ (the
smallest size in Fig. 2; larger sizes would be REDUCED for CPU); survival P_s(t) at λ = 0.065
(Fig. 3a).

| Path (draft) | Value | Draft label | Quote | Page | Your mark |
|---|---|---|---|---|---|
| `network.model` | BA growth with preferential attachment | STATED | "every time step a new vertex is added, with m links that are connected to an old node i with probability ki/ P j kj" | 5 | ✔ (Hassan) |
| `network.edges_per_new_node` (m) | 3 | STATED | "In this work we take m = 3." | 5 | ✔ (Hassan) |
| `network.initial_nodes` (m0) | small, disconnected (no number) | NOT STATED (value) | "We start from a small number m0 of disconnected nodes" | 5 | ✔ (Hassan) |
| `network.mean_degree` | ⟨k⟩ = 2m = 6 | DERIVED | "average connectivity ⟨k⟩= 2m" | 5 | ✔ (Hassan) |
| `epidemic.recovery_rate` (δ) | 1 | STATED | "Without lack of generality, we can set δ = 1." | 3 | ✔ (Hassan) |
| `epidemic.initial_infected_fraction` | 0.5 | STATED | "Initially we infect half of the nodes in the network" | 5 | ✔ (Hassan) |
| `epidemic.update` | parallel | STATED | "iterate the rules of the SIS model with parallel updating" | 5 | ✔ (Hassan) |
| `analysis.starting_configurations` | at least 100 | STATED | "averaging over at least 100 diﬀerent starting conﬁgurations" | 5 | ✔ (Hassan) |
| `analysis.network_realisations` | at least 10 | STATED | "performed on at least 10 diﬀerent realizations of the random networks" | 5 | ✔ (Hassan) |
| `fig2.sizes` | N = 10⁵, 5×10⁵, 10⁶, 5×10⁶, 8.5×10⁶ | STATED | "N = 105 (+), N = 5×105 (✷), N = 106 (×), N = 5 × 106 (◦), and N = 8.5 × 106 (✸)" | 12 | ✔ (Hassan) |
| `fig3a.lambda` / sizes | λ = 0.065; N = 6.25×10³, 1.25×10⁴, 2.5×10⁴, 5×10⁵ | STATED | "Surviving probability Ps(t) for a spreading rate λ = 0.065 in scale-free networks of size N = 5 × 105 (✷), N = 2.5 × 104 (✸), N = 1.25 × 104 (△), and N = 6.25 × 103" | 13 | ✔ (Hassan) |
| `fig3b.lambda_and_size` | λ = 0.1, N = 5×10⁵ | STATED | "in a SF network of size N = 5 × 105 and spreading rate λ = 0.1" | 13 | ✔ (Hassan) |
| infection rule per step (per infected neighbour, or once if any neighbour is infected) | — | NOT STATED clearly | "each susceptible (healthy) node is infected with rate ν if it is connected to one or more infected nodes" (p. 3) reads as "once if any"; please judge | 3 | ? (Hassan): p. 3: "with rate ν if it is connected to one or more infected nodes"; the qualitative rule is stated, the discrete-step implementation is not; ambiguous |
| `run.transient_steps`, `run.averaging_window` | — | NOT STATED | | — | ✔ (Hassan) |
| `fig2.lambda_grid` | — | NOT STATED (only readable from the figure) | | — | ✔ (Hassan) |
| (added by Hassan: MISSING) | Effective spreading rate definition λ = ν/δ (p. 3); BA network degree distribution P(k) ~ k^(-3) (p. 5) and P(k) = 2m²/k³ (p. 7). | added by Hassan | — | 3, 5, 7 | added by Hassan |

**Targets:**

| Target | Value | Quote | Page | Your mark |
|---|---|---|---|---|
| Epidemic threshold | λc = 0 (no threshold) | "the absence of an epidemic threshold, i.e., λc = 0" | 5 | ✔ (Hassan) |
| Prevalence law (analytic) | ρ ≃ 2 e^(−1/(mλ)) | "ρ = 2e−1/mλ + h.o." | 7 | ✔ (Hassan) |
| Prevalence law (fit) | ρ ∼ exp(−C/λ); **C has no printed value** (figure only) | "decays with decreasing λ as ρ ∼exp(−C/λ), where C is a constant" | 5 | ✔ (Hassan) |

- [ ] Nothing stated is missing from the table above. **Hassan: no** (see the row added by Hassan).

---

## R4 Welling & Teh 2011 (author copy, 8 pages)

**Experiment for a Study:** §5.1, the two-parameter mixture of Gaussians (seconds on CPU).
§5.2 (logistic regression on a9a) needs the a9a file (LIBSVM) in the dataset cache; its step
sizes are unstated, which makes it an E5 candidate. §5.3 (ICA) is out of scope.

| Path (draft) | Value | Draft label | Quote | Page | Your mark |
|---|---|---|---|---|---|
| `model.prior_var_theta1` (σ1²) | 10 | STATED | "where σ2 1 = 10, σ2 2 = 1 and σ2 x = 2" | 5 | ✔ (Hassan) |
| `model.prior_var_theta2` (σ2²) | 1 | STATED | same quote | 5 | ✔ (Hassan) |
| `model.likelihood_var` (σx²) | 2 | STATED | same quote | 5 | ✔ (Hassan) |
| `data.n_points` | 100 | STATED | "100 data points are drawn from the model with θ1 = 0 and θ2 = 1" | 5 | ✔ (Hassan) |
| `data.true_theta` | θ1 = 0, θ2 = 1 | STATED | same quote | 5 | ✔ (Hassan) |
| `optimization.batch_size` (§5.1) | 1 | STATED | "with a batch-size of 1 and using 10000 sweeps through the whole dataset" | 5 | ✔ (Hassan) |
| `optimization.sweeps` (§5.1) | 10,000 | STATED | same quote | 5 | ✔ (Hassan) |
| `optimization.step_size_schedule` | ε_t = a(b + t)^(−γ) | STATED | "The step sizes are ϵt = a(b + t)−γ where γ = .55" | 5 | ✔ (Hassan) |
| `optimization.step_size_decay` (γ) | 0.55 | STATED | same quote | 5 | ✔ (Hassan) |
| `optimization.step_size_range` | from 0.01 to 0.0001 over the run | STATED | "a and b are set such that ϵt decreases from .01 to .0001 over the duration of the run" | 5 | ✔ (Hassan) |
| `optimization.a`, `optimization.b` | solved from the range and T = 10⁶ updates | DERIVED | (10,000 sweeps × 100 points at batch size 1) | 5 | ✔ (Hassan) |
| `optimization.initial_theta` | — | NOT STATED | | — | ✔ (Hassan) |
| `run.seeds` (§5.1) | — | NOT STATED | | — | ✔ (Hassan) |
| `model.prior` (§5.2) | Laplace, scale 1 | STATED | "We use a Laplace prior for β with a scale of 1." | 5 | ✔ (Hassan) |
| `data.dataset` (§5.2) | a9a: 32,561 observations, 123 features | STATED | "the a9a dataset … It consists of 32561 observations and 123 features" | 5 | ✔ (Hassan) |
| `optimization.batch_size` (§5.2) | 10 | STATED | "we used batch sizes of 10" | 5 | ✔ (Hassan) |
| `analysis.runs` (§5.2) | 50 | STATED | "Results from 50 runs are shown in Figure 3" | 5–6 | ✔ (Hassan) |
| `data.split` (§5.2) | 80% train / 20% test, random per run | STATED | "trained on a random 80% of the dataset and tested on the other 20% in each run" | 6 | ✔ (Hassan) |
| `optimization.step_sizes` (§5.2) | — | **NOT STATED** | | — | ✔ (Hassan) |
| (added by Hassan: MISSING) | §5.1 Gaussian mixture generative equations (θ1 ~ N(0, σ1²), θ2 ~ N(0, σ2²), x_i ~ 1/2 N(θ1, σx²) + 1/2 N(θ1+θ2, σx²), p. 5) and §5.2 logistic likelihood/gradient equations (Eqs. 12–13, p. 5). | added by Hassan | — | 5 | added by Hassan |

**Targets:** none printed as numbers. §5.1 states a qualitative result I would record as a
check, not a scored target: the posterior has "a secondary mode at θ1 = 1, θ2 = −1" (p. 5).
§5.2's accuracy is in a raster figure (Fig. 3), so it is not an E2 target.

**Hassan:** CHECK secondary mode θ1=1, θ2=-1: ✔

- [ ] Nothing stated is missing from the table above. **Hassan: no** (see the row added by Hassan).

---

## What happens after you confirm

1. EVALUATION_PLAN gets the real-paper part as a new version (sizes, papers, scoring) **before**
   any extraction of these papers runs.
2. Four extractions as one Message Batch (estimate about $0.40–0.80 at batch prices; within the
   stage cap).
3. E1 is reported on your confirmed rows only, with the real papers apart from the SynthPapers.
