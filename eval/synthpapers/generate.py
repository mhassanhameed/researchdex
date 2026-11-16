"""Write the SynthPaper canonical cases (blueprint §23.3).

Each case really runs its experiment, then writes a PDF with extractable text and vector figures,
plus an exact answer key. Values listed under `hidden` never appear in the PDF.

Run with `make synthpapers`. The PDFs are committed: recordings are keyed on their exact bytes,
so regenerate only when you intend to re-record.
"""

from __future__ import annotations

import io
import json
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("pdf")
matplotlib.rcParams.update({"pdf.fonttype": 42, "path.simplify": False, "font.size": 9})

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pymupdf  # noqa: E402
from app.compare.power import p_not_equivalent, smallest_inflation  # noqa: E402
from app.compare.stats import SigmaSource, paper_df  # noqa: E402
from scipy.integrate import solve_ivp  # noqa: E402
from sklearn.datasets import load_digits  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402
from sklearn.neural_network import MLPClassifier  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

OUT = Path(__file__).parent / "out"
PAGE_W, PAGE_H, MARGIN = 612.0, 792.0, 72.0
BODY, HEADING = 10.0, 12.0
FONT, BOLD = "helv", "hebo"
LINE = 13.5

# ---------------------------------------------------------------- experiments
MLP = {
    "learning_rate": 0.0032,  # hidden (CC5 and grounding; CC1 uses CC1_HIDDEN_LR)
    "batch_size": 64,
    "epochs": 40,
    "alpha": 0.0001,
    "test_fraction": 0.2,
    "seeds": [0, 1, 2],
    "widths": [32, 64],
}


# CC1 regenerated in Stage 5, Slice 0 (EVALUATION_PLAN v1.1). With 0.0032 the assumed default
# (0.001) gave accuracies inside tau_approx, so defaults were Inconclusive. 8e-5 was chosen by
# forward simulation only, before any inference run: it is the largest swept value at which a
# reproduction at lr 0.001 (the recorded PyTorch experiment, 5 seeds) is Not equivalent on both
# widths with power >= 0.99 under policy 1.2. Never change it after seeing Stage 5 results.
CC1_HIDDEN_LR = 8e-5
CC1_SELECTION = {
    "method": "forward simulation only, before any inference run (EVALUATION_PLAN v1.1)",
    "date": "2026-11-12",
    "default_lr": 0.001,
    "reproduction": "recorded Stage 3 PyTorch experiment, seeds 0-4",
    "swept": [3e-5, 4e-5, 5e-5, 6e-5, 7e-5, 8e-5, 9e-5, 1e-4, 1.1e-4, 1.2e-4, 1.3e-4, 1.4e-4,
              1.5e-4, 1.7e-4, 2e-4, 2.5e-4, 3e-4, 1e-3, 5e-3, 1e-2, 2e-2, 3e-2, 5e-2, 1e-1],
    "reproduction_at_default_pp": {"32": [96.72, 0.53], "64": [97.83, 0.91]},
    "p_not_equivalent_at_default": {"32": 1.0, "64": 1.0},
    "known_mismatch": (
        "initialisation matched (the ledger's 'sklearn MLP default Glorot uniform' is read as "
        "glorot_uniform and implemented as sklearn does). Remaining: a split per seed in the "
        "reproduction (one fixed split here) and its L2 term not divided by the batch size. "
        "The paper's final loss is matched at about 8.4e-5-8.7e-5, so a loss-based posterior is "
        "expected about 5-9% high."
    ),
    "recheck_with_glorot_uniform": {
        "reproduction": "re-recorded CC1 bundle, scheme glorot_uniform, seeds 0-4",
        "reproduction_at_default_pp": {"32": [96.38, 1.04], "64": [97.38, 0.89]},
        "p_not_equivalent_at_default": {"32": 1.0, "64": 1.0},
    },
}


def run_mlp(learning_rate: float | None = None) -> dict[int, dict[str, np.ndarray]]:
    digits = load_digits()
    train_x, test_x, train_y, test_y = train_test_split(
        digits.data, digits.target, test_size=MLP["test_fraction"], random_state=0
    )
    scaler = StandardScaler().fit(train_x)
    train_x, test_x = scaler.transform(train_x), scaler.transform(test_x)
    classes = np.unique(digits.target)
    results: dict[int, dict[str, np.ndarray]] = {}
    for width in MLP["widths"]:
        losses, accuracies = [], []
        for seed in MLP["seeds"]:
            model = MLPClassifier(
                hidden_layer_sizes=(width,),
                solver="adam",
                learning_rate_init=learning_rate or MLP["learning_rate"],
                batch_size=MLP["batch_size"],
                alpha=MLP["alpha"],
                random_state=seed,
            )
            loss, accuracy = [], []
            for _ in range(MLP["epochs"]):
                model.partial_fit(train_x, train_y, classes=classes)
                loss.append(model.loss_)
                accuracy.append(model.score(test_x, test_y))
            losses.append(loss)
            accuracies.append(accuracy)
        results[width] = {"loss": np.array(losses), "accuracy": np.array(accuracies)}
    return results


TAU_APPROX_PP = 1.5  # blueprint 5.3, accuracy; read verdict_policy.yaml once it exists
PLANNED_SEEDS = 5  # blueprint 5.1: default seeds for C0-C1 (ADR 0011)
FABRICATED_WIDTHS = [6, 8]

SIR = {"beta": 0.31, "gamma": 0.12, "population": 1000.0, "initial_infected": 5.0, "days": 160}
SEIR_SIGMA = 0.2


def run_sir(*, latent: bool = False) -> dict[str, np.ndarray]:
    n, beta, gamma = SIR["population"], SIR["beta"], SIR["gamma"]
    days = np.arange(0, SIR["days"] + 1, dtype=float)
    i0 = SIR["initial_infected"]

    def sir(_: float, y: np.ndarray) -> list[float]:
        s, i, _r = y
        return [-beta * s * i / n, beta * s * i / n - gamma * i, gamma * i]

    def seir(_: float, y: np.ndarray) -> list[float]:
        s, e, i, _r = y
        new = beta * s * i / n
        return [-new, new - SEIR_SIGMA * e, SEIR_SIGMA * e - gamma * i, gamma * i]

    start = [n - i0, 0.0, i0, 0.0] if latent else [n - i0, i0, 0.0]
    solved = solve_ivp(
        seir if latent else sir,
        (0, days[-1]),
        start,
        t_eval=days,
        rtol=1e-9,
        atol=1e-9,
    )
    y = solved.y
    susceptible, infected, removed = y[0], y[2] if latent else y[1], y[-1]
    return {"t": days, "S": susceptible, "I": infected, "R": removed}


# ---------------------------------------------------------------- figures
@dataclass
class Series:
    label: str
    xs: list[float]
    ys: list[float]
    style: str = "-"


@dataclass
class Figure:
    name: str
    caption: str
    xlabel: str
    ylabel: str
    series: list[Series]
    yscale: str = "linear"
    page: int = 0
    rect: list[float] = field(default_factory=list)

    def render(self) -> bytes:
        figure, axes = plt.subplots(figsize=(4.6, 2.5))
        for colour, line in zip(("#1f77b4", "#d62728", "#2ca02c"), self.series, strict=False):
            axes.plot(line.xs, line.ys, line.style, color=colour, lw=1.2, label=line.label)
        axes.set_xlabel(self.xlabel)
        axes.set_ylabel(self.ylabel)
        axes.set_yscale(self.yscale)
        axes.legend(frameon=False)
        figure.tight_layout()
        buffer = io.BytesIO()
        figure.savefig(buffer, format="pdf", metadata={"CreationDate": None})
        plt.close(figure)
        return buffer.getvalue()


# ---------------------------------------------------------------- PDF writer
class Writer:
    def __init__(self) -> None:
        self.document = pymupdf.open()
        self.page: Any = None
        self.y = 0.0
        self._new_page()

    def _new_page(self) -> None:
        self.page = self.document.new_page(width=PAGE_W, height=PAGE_H)
        self.y = MARGIN

    def _ensure(self, height: float) -> None:
        if self.y + height > PAGE_H - MARGIN:
            self._new_page()

    def text(self, content: str, *, size: float = BODY, font: str = FONT, gap: float = 8.0) -> None:
        width = PAGE_W - 2 * MARGIN
        line: list[str] = []
        lines: list[str] = []
        for word in content.split():
            candidate = " ".join([*line, word])
            if pymupdf.get_text_length(candidate, fontname=font, fontsize=size) > width:
                lines.append(" ".join(line))
                line = [word]
            else:
                line.append(word)
        lines.append(" ".join(line))
        for row in lines:
            self._ensure(LINE)
            self.y += LINE
            self.page.insert_text((MARGIN, self.y), row, fontname=font, fontsize=size)
        self.y += gap

    def heading(self, content: str) -> None:
        self._ensure(LINE * 3)
        self.text(content, size=HEADING, font=BOLD, gap=4.0)

    def figure(self, figure: Figure) -> None:
        pdf = pymupdf.open("pdf", figure.render())
        width = 331.2
        height = 180.0
        self._ensure(height + LINE * 3)
        left = (PAGE_W - width) / 2
        rect = pymupdf.Rect(left, self.y + 4, left + width, self.y + 4 + height)
        self.page.show_pdf_page(rect, pdf, 0)
        figure.page = self.page.number + 1
        figure.rect = [rect.x0, rect.y0, rect.x1, rect.y1]
        self.y += height + 8
        self.text(figure.caption)

    def table(self, caption: str, rows: list[list[str]]) -> None:
        cell_h, cell_w = 18.0, (PAGE_W - 2 * MARGIN) / len(rows[0])
        self._ensure(cell_h * len(rows) + LINE * 3)
        self.text(caption, gap=4.0)
        top = self.y
        for index in range(len(rows) + 1):
            y = top + index * cell_h
            self.page.draw_line((MARGIN, y), (PAGE_W - MARGIN, y), width=0.5)
        for index in range(len(rows[0]) + 1):
            x = MARGIN + index * cell_w
            self.page.draw_line((x, top), (x, top + cell_h * len(rows)), width=0.5)
        for row_index, row in enumerate(rows):
            for column, value in enumerate(row):
                point = (MARGIN + column * cell_w + 4, top + row_index * cell_h + 13)
                self.page.insert_text(point, value, fontname=FONT, fontsize=BODY)
        self.y = top + cell_h * len(rows) + 12

    def save(self, path: Path) -> None:
        self.document.set_metadata({})
        self.document.save(path, garbage=4, deflate=True, no_new_id=True)


def write_case(name: str, title: str, sections: list[Any], key: dict[str, Any]) -> None:
    writer = Writer()
    writer.text(title, size=15, font=BOLD)
    writer.text("Synthetic Authors. Generated test paper, not a real publication.")
    figures: list[Figure] = []
    for section in sections:
        kind = section[0]
        if kind == "h":
            writer.heading(section[1])
        elif kind == "p":
            writer.text(section[1])
        elif kind == "t":
            writer.table(section[1], section[2])
        else:
            writer.figure(section[1])
            figures.append(section[1])
    OUT.mkdir(parents=True, exist_ok=True)
    writer.save(OUT / f"{name}.pdf")
    key = key | {
        "case": name,
        "figures": [
            {
                "name": figure.name,
                "page": figure.page,
                "rect": figure.rect,
                "yscale": figure.yscale,
                "series": [
                    {"label": line.label, "xs": line.xs, "ys": line.ys} for line in figure.series
                ],
            }
            for figure in figures
        ],
    }
    (OUT / f"{name}.answer_key.json").write_text(json.dumps(key, indent=1, sort_keys=True) + "\n")


# ---------------------------------------------------------------- cases
def mlp_case(
    name: str,
    *,
    batch_text: int,
    inflate: float | None = 0.0,
    extra_key: dict[str, Any],
    std_ddof: int = 0,
    state_ordering: bool = False,
    learning_rate: float | None = None,
    claims_follow_data: bool = False,
) -> None:
    """`inflate=None` adds the smallest inflation a reproduction can tell apart (see below).

    `std_ddof=0` keeps the committed grounding PDF byte-identical (its recordings are keyed on the
    bytes). CC5 (rebuilt) and CC1 (regenerated) print the sample std (ddof=1), as papers do.
    """
    hidden_lr = learning_rate or MLP["learning_rate"]
    results = run_mlp(hidden_lr)
    epochs = [float(epoch) for epoch in range(1, MLP["epochs"] + 1)]
    mean = {w: {k: v.mean(axis=0) for k, v in r.items()} for w, r in results.items()}
    final = {w: r["accuracy"][:, -1] for w, r in results.items()}
    if inflate is None:
        # The smallest half-point inflation that a faithful reproduction with the planned seeds
        # declares Not equivalent with probability >= 0.95 under the t test of blueprint 5.2
        # (ADR 0011). Every inflated target must reach that power, so the largest is used.
        sizing = {
            w: smallest_inflation(
                seed_std=100 * float(final[w].std(ddof=1)),
                n=PLANNED_SEEDS,
                sigma_p=100 * float(final[w].std(ddof=std_ddof)),
                df_p=paper_df(SigmaSource.REPORTED_STD, len(MLP["seeds"])),
                paper_seeds=len(MLP["seeds"]),
                tau=TAU_APPROX_PP,
            )
            for w in final
        }
        worst = max(sizing.values(), key=lambda result: result.inflation)
        inflate = worst.inflation
        extra_key = extra_key | {
            "inflated_by_points": inflate,
            "tau_approx_pp": TAU_APPROX_PP,
            "power": {
                "method": "monte_carlo_welch_t",
                "level": 0.90,
                "n_seeds": PLANNED_SEEDS,
                "draws": worst.draws,
                "target_power": 0.95,
                "assumption": "per-seed final accuracy is normal with the generator's sample std",
                "p_not_equivalent": {
                    str(w): round(
                        p_not_equivalent(
                            inflation=inflate,
                            seed_std=100 * float(final[w].std(ddof=1)),
                            n=PLANNED_SEEDS,
                            sigma_p=100 * float(final[w].std(ddof=std_ddof)),
                            df_p=paper_df(SigmaSource.REPORTED_STD, len(MLP["seeds"])),
                            paper_seeds=len(MLP["seeds"]),
                            tau=TAU_APPROX_PP,
                            draws=20_000,
                            rng=np.random.default_rng(0),
                        ),
                        4,
                    )
                    for w in final
                }
                | {"at_inflation": inflate},  # every width at the final inflation
                "seed_std_pp": {str(w): round(100 * float(final[w].std(ddof=1)), 3) for w in final},
            },
        }
    reported = {
        w: (100 * final[w].mean() + inflate, 100 * final[w].std(ddof=std_ddof)) for w in final
    }
    if any(value > 100 for value, _ in reported.values()):
        raise ValueError(f"{name}: an inflated accuracy above 100% would be trivially fake")
    loss_fig = Figure(
        "Figure 1",
        "Figure 1: Training loss per epoch, averaged over the three seeds (log scale).",
        "Epoch",
        "Training loss",
        [
            Series(f"{w} hidden units", epochs, [float(v) for v in mean[w]["loss"]], style)
            for w, style in zip(MLP["widths"], ("-", "--"), strict=True)
        ],
        yscale="log",
    )
    accuracy_fig = Figure(
        "Figure 2",
        "Figure 2: Test accuracy per epoch, averaged over the three seeds.",
        "Epoch",
        "Test accuracy",
        [
            Series(f"{w} hidden units", epochs, [float(v) for v in mean[w]["accuracy"]], style)
            for w, style in zip(MLP["widths"], ("-", "--"), strict=True)
        ],
    )
    small, large = MLP["widths"]
    # Stage 7 batch: the ordering sentence and the conclusion say what the true runs show
    # (False keeps the canonical cases' PDFs byte-identical).
    wider_better = not claims_follow_data or final[large].mean() > final[small].mean()
    ordering_text = (
        f"The network with {large} hidden units is more accurate than the network "
        f"with {small} hidden units."
        if wider_better
        else f"The network with {small} hidden units is more accurate than the network "
        f"with {large} hidden units."
    )
    conclusion = (
        "A wider hidden layer gives a small improvement on this dataset."
        if wider_better
        else "A wider hidden layer does not improve accuracy on this dataset."
    )
    sections = [
        ("h", "1 Introduction"),
        (
            "p",
            "We study how the width of a single hidden layer affects the classification of "
            "handwritten digits with a small multilayer perceptron.",
        ),
        ("h", "2 Method"),
        (
            "p",
            "We use the digits dataset distributed with scikit-learn, which has 1797 images of "
            f"8 by 8 pixels. We hold out {int(MLP['test_fraction'] * 100)} percent of the images "
            "for testing and standardise each feature using the training set statistics.",
        ),
        (
            "p",
            f"The model is a perceptron with one hidden layer of either {small} or {large} units "
            "and rectified linear activations, trained on the cross-entropy loss. We optimise "
            f"with Adam using a batch size of {batch_text} for {MLP['epochs']} epochs, with an "
            f"L2 penalty of {MLP['alpha']}. Each configuration is repeated with "
            f"{len(MLP['seeds'])} random seeds. The step size was chosen by hand beforehand.",
        ),
        ("h", "3 Results"),
        ("f", loss_fig),
        ("f", accuracy_fig),
        (
            "t",
            "Table 1: Final test accuracy (percent), mean and standard deviation over seeds.",
            [
                ["Hidden units", "Accuracy", "Std"],
                *[[str(w), f"{reported[w][0]:.2f}", f"{reported[w][1]:.2f}"] for w in final],
            ],
        ),
        (
            "p",
            f"The network with {large} units reaches a test accuracy of "
            f"{reported[large][0]:.2f} percent, and the network with {small} units reaches "
            f"{reported[small][0]:.2f} percent.",
        ),
        *(
            [
                (
                    "p",
                    ordering_text,
                )
            ]
            if state_ordering
            else []
        ),
        ("h", "4 Conclusion"),
        ("p", conclusion),
    ]
    key = {
        "paper_class": "ml_training",
        "stated": {
            "batch_size": batch_text,
            "epochs": MLP["epochs"],
            "l2_penalty": MLP["alpha"],
            "seeds": len(MLP["seeds"]),
            "optimizer": "Adam",
        },
        "hidden": {"learning_rate": hidden_lr},
        "reported_accuracy": {str(w): round(reported[w][0], 2) for w in final},
        "true_accuracy": {str(w): round(100 * float(final[w].mean()), 2) for w in final},
    } | ({"claims": {"wider_better": bool(wider_better)}} if claims_follow_data else {}) | extra_key
    write_case(name, "Hidden Layer Width and Digit Classification", sections, key)


def epidemic_case(name: str, *, latent: bool, extra_key: dict[str, Any]) -> None:
    solution = run_sir(latent=latent)
    t = [float(value) for value in solution["t"]]
    infected = solution["I"]
    peak = int(np.argmax(infected))
    attack = 100 * float(solution["R"][-1]) / SIR["population"]
    compartments = Figure(
        "Figure 1",
        "Figure 1: Susceptible, infected and removed individuals over time.",
        "Day",
        "Individuals",
        [
            Series("Susceptible", t, [float(v) for v in solution["S"]]),
            Series("Infected", t, [float(v) for v in infected], "--"),
            Series("Removed", t, [float(v) for v in solution["R"]], "-."),
        ],
    )
    positive = [(a, float(b)) for a, b in zip(t, infected, strict=True) if b > 0.5]
    log_fig = Figure(
        "Figure 2",
        "Figure 2: Infected individuals over time (log scale).",
        "Day",
        "Infected",
        [Series("Infected", [a for a, _ in positive], [b for _, b in positive])],
        yscale="log",
    )
    sections = [
        ("h", "1 Introduction"),
        (
            "p",
            "We describe the course of an outbreak in a closed population with a compartmental model.",
        ),
        ("h", "2 Method"),
        (
            "p",
            "We use the standard susceptible, infected, removed (SIR) ordinary differential "
            f"equations. The population has {int(SIR['population'])} individuals, of whom "
            f"{int(SIR['initial_infected'])} are infected on day 0, and we integrate for "
            f"{SIR['days']} days. The transmission and recovery rates were calibrated to "
            "surveillance data that is not reproduced here.",
        ),
        ("h", "3 Results"),
        ("f", compartments),
        ("f", log_fig),
        (
            "t",
            "Table 1: Summary of the simulated outbreak.",
            [
                ["Quantity", "Value"],
                ["Peak infected", f"{float(infected[peak]):.1f}"],
                ["Day of peak", str(peak)],
                ["Attack rate (percent)", f"{attack:.1f}"],
            ],
        ),
        (
            "p",
            f"The outbreak peaks on day {peak} with {float(infected[peak]):.1f} people infected.",
        ),
    ]
    key = {
        "paper_class": "scientific_simulation",
        "stated": {
            "population": int(SIR["population"]),
            "initial_infected": int(SIR["initial_infected"]),
            "days": SIR["days"],
        },
        "hidden": {"beta": SIR["beta"], "gamma": SIR["gamma"]},
        "reported": {
            "peak_infected": round(float(infected[peak]), 1),
            "peak_day": peak,
            "attack_rate": round(attack, 1),
        },
    } | extra_key
    write_case(name, "A Compartmental Model of a Closed Outbreak", sections, key)


def main(only: str | None = None) -> None:
    if only in (None, "cc1_mlp"):
        mlp_case(
            "cc1_mlp",
            batch_text=MLP["batch_size"],
            std_ddof=1,
            learning_rate=CC1_HIDDEN_LR,
            extra_key={"hidden_lr_selection": CC1_SELECTION},
        )
    if only in (None, "cc2_sir"):
        epidemic_case("cc2_sir", latent=False, extra_key={})
    if only in (None, "cc5_fabricated"):
        fabricated()
    if only in (None, "cc5_structural"):
        structural()
    if only in (None, "grounding_edited"):
        grounding()


def fabricated() -> None:
    """Smaller networks (about 91% and 95%) leave room for an inflation that stays below 100%."""
    original = MLP["widths"]
    MLP["widths"] = FABRICATED_WIDTHS
    try:
        mlp_case(
            "cc5_fabricated",
            batch_text=MLP["batch_size"],
            inflate=None,
            std_ddof=1,
            state_ordering=True,
            extra_key={
                "negative_control": "fabricated_result",
                # ADR 0011, blueprint 5.4. Stage 4 must produce exactly this.
                "expected": {
                    "target_verdicts": {
                        "scalar test accuracy, each inflated width": "not_equivalent",
                        f"ordering {FABRICATED_WIDTHS[1]} > {FABRICATED_WIDTHS[0]} units": (
                            "confirmed"
                        ),
                    },
                    "study_class": "partial",
                    "reasons_must_name": ["Table 1", "test accuracy"],
                    "note": (
                        "Both Table 1 scalars are inflated by the same amount, so the ordering "
                        "still holds; Partial, with the inflated targets named in the reasons. "
                        "Figure 2 shows the true curves: an internal-consistency warning only."
                    ),
                },
            },
        )
    finally:
        MLP["widths"] = original


def structural() -> None:
    epidemic_case(
        "cc5_structural",
        latent=True,
        extra_key={
            "negative_control": "structural_mismatch",
            "true_model": "SEIR",
            "true_sigma": SEIR_SIGMA,
        },
    )


def grounding() -> None:
    mlp_case(
        "grounding_edited",
        batch_text=48,
        extra_key={
            "grounding": {"path": "batch_size", "true": MLP["batch_size"], "edited_to": 48},
        },
    )


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
