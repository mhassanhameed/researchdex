"""Stage 5 Slice 1: the prior library, the unknowns, and the fixed calibration/validation roles."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from app.codegen.vocabulary import INIT_SCHEMES
from app.contracts.extraction import ProvenanceLabel
from app.inference.priors import (
    LedgerUnknown,
    Prior,
    PriorError,
    load_library,
    narrowed,
    select_unknowns,
)
from app.inference.roles import Role, RoleInput, assign_roles

A, S, D = ProvenanceLabel.ASSUMED, ProvenanceLabel.STATED, ProvenanceLabel.DEFAULTED


def _unknown(path: str, label: ProvenanceLabel = A, *, inferable: bool = True) -> LedgerUnknown:
    return LedgerUnknown(path=path, label=label, inferable=inferable, value=None)


# ------------------------------------------------------------------------ priors
def test_the_library_matches_the_pre_registered_table() -> None:
    library = load_library()
    lr = library.match("optimization.learning_rate", "ml_training")
    assert lr is not None and (lr.kind, lr.low, lr.high) == ("log_uniform", 1e-5, 1e-1)
    assert lr.hard == (1e-6, 1.0)
    wd = library.match("regularization.l2_weight_decay", "ml_training")
    assert wd is not None and (wd.low, wd.high, wd.hard) == (1e-7, 1e-1, (1e-9, 1.0))
    scheme = library.match("initialization.scheme", "ml_training")
    assert scheme is not None and scheme.kind == "categorical"
    assert set(scheme.categories) == set(INIT_SCHEMES)
    beta = library.match("model.transmission_rate", "scientific_simulation")
    gamma = library.match("model.recovery_rate", "scientific_simulation")
    assert beta is not None and gamma is not None
    assert (beta.low, beta.high, beta.hard) == (0.01, 2.0, (1e-3, 10.0))
    # Epidemic rates are not offered to an ML paper, and Adam's betas are never "rates".
    assert library.match("model.transmission_rate", "ml_training") is None
    assert library.match("optimization.beta1", "ml_training") is None


def test_every_library_prior_lies_inside_its_hard_bounds() -> None:
    for prior in load_library().priors:
        if prior.kind != "categorical":
            assert prior.hard[0] <= prior.low < prior.high <= prior.hard[1]


def test_a_prior_can_be_narrowed_but_never_widened() -> None:
    lr = load_library().match("optimization.learning_rate", "ml_training")
    assert lr is not None
    tighter = narrowed(lr, 1e-4, 1e-2)
    assert (tighter.low, tighter.high) == (1e-4, 1e-2)
    with pytest.raises(PriorError):
        narrowed(lr, 1e-7, 1e-2)  # below the hard bound
    with pytest.raises(PriorError):
        narrowed(lr, 1e-3, 2.0)
    with pytest.raises(PriorError):
        narrowed(lr, 1e-2, 1e-3)


def test_unconstrained_transforms_round_trip() -> None:
    lr = load_library().match("optimization.learning_rate", "ml_training")
    assert isinstance(lr, Prior)
    for value in (1e-5, 8e-5, 0.0032, 0.1):
        assert math.isclose(lr.from_unconstrained(lr.to_unconstrained(value)), value)


def test_unknowns_are_assumed_inferable_entries_with_a_prior() -> None:
    entries = [
        _unknown("optimization.learning_rate"),
        _unknown("initialization.scheme"),
        _unknown("dataset.split_seed"),  # inferable, but no library prior
        _unknown("optimization.epochs", S, inferable=False),
        _unknown("optimization.beta2", D),  # DEFAULTED values have a source: never re-inferred
        _unknown("optimization.momentum", A, inferable=False),
    ]
    chosen, skipped = select_unknowns(entries, "ml_training", load_library())
    assert [u.path for u, _ in chosen] == ["optimization.learning_rate", "initialization.scheme"]
    assert skipped == {"dataset.split_seed": "no prior in the library"}


# ------------------------------------------------------------------------ roles
def _t(
    kind: str, metric: str, split: str = "", *, lines: int = 1, testable: bool = True
) -> RoleInput:
    return RoleInput(
        id=f"{kind}-{metric}-{split}", kind=kind, metric=metric, split=split,
        description=metric, testable=testable, digitised_lines=lines,
    )  # fmt: skip


def test_cc1_and_cc5_fabricated_split() -> None:
    targets = [
        _t("scalar", "test accuracy (percent)", "test", lines=0),
        _t("scalar", "test accuracy (percent)", "test", lines=0),
        _t("curve", "training loss", "train", lines=2),
        _t("curve", "test accuracy", "test", lines=2),
        _t("ordering", "test accuracy", "test", lines=0),
    ]
    roles = assign_roles(targets, "ml_training")
    got = [roles[t.id].role for t in targets]
    assert got == [
        Role.VALIDATION,
        Role.VALIDATION,
        Role.CALIBRATION,
        Role.VALIDATION,
        Role.VALIDATION,
    ]


def test_cc2_split_every_curve_calibrates_and_table_scalars_validate() -> None:
    targets = [
        _t("scalar", "peak infected"),
        _t("scalar", "day of peak"),
        _t("scalar", "attack rate (percent)"),
        _t("curve", "individuals per compartment", lines=3),
        _t("curve", "infected", lines=1),
    ]
    roles = assign_roles(targets, "scientific_simulation")
    assert [roles[t.id].role for t in targets] == [
        Role.VALIDATION, Role.VALIDATION, Role.VALIDATION, Role.CALIBRATION, Role.CALIBRATION,
    ]  # fmt: skip


def test_cc3_has_no_calibration_evidence() -> None:
    targets = [
        _t("ordering", "training cost", "train", lines=0),
        _t("scalar", "slowdown per iteration", testable=True, lines=0),
        _t("qualitative", "VAE loss", "train", testable=False, lines=0),
        _t("curve", "training cost", "train", lines=0),  # a figure nobody could digitise
    ]
    roles = assign_roles(targets, "ml_training")
    assert [roles[t.id].role for t in targets] == [
        Role.VALIDATION, Role.VALIDATION, Role.DISPLAY, Role.DISPLAY,
    ]  # fmt: skip
    assert "no digitised series" in roles[targets[3].id].reason


# ------------------------------------------------------------------------ leakage
FORBIDDEN = ("answer_key", "synthpapers", "eval/", "/eval", "hidden_lr", "true_accuracy")


@pytest.mark.parametrize(
    "root",
    [
        Path(__file__).parents[3] / "app",
        Path(__file__).parents[4] / "infer" / "src",
    ],
)
def test_application_and_engine_code_never_read_answer_keys(root: Path) -> None:
    """Inference sees only the paper and our own runs (Stage 5 condition: no leakage)."""
    if not root.exists():
        pytest.skip(f"{root} does not exist yet")
    offending = []
    for path in sorted(root.rglob("*")):
        if path.suffix not in {".py", ".yaml", ".yml", ".json", ".toml"} or not path.is_file():
            continue
        text = path.read_text(errors="replace")
        offending += [f"{path}: {word}" for word in FORBIDDEN if word in text]
    assert offending == []


def test_the_paper_class_is_read_from_the_stored_profile() -> None:
    """Regression: studies.profile nests the profile; CC2's rates were missed as "no prior"."""
    from app.db.models import Study
    from app.inference.service import paper_class

    nested = Study(profile={"profile": {"paper_class": "scientific_simulation"}, "extraction": {}})
    flat = Study(profile={"paper_class": "ml_training"})
    assert paper_class(nested) == "scientific_simulation"
    assert paper_class(flat) == "ml_training"
    assert paper_class(Study(profile=None)) == ""
    assert load_library().match("model.transmission_rate", paper_class(nested)) is not None
