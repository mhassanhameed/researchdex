"""Run scopes approved by the user (Stage 3 plan). A Study's `run_scope` must hold this exact text
for its Coder conversation to replay, because the scope is part of the recorded opening."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from app.compute.planner import GPU_CLASSES
from app.contracts.extraction import ComputeClass

CC3_SCOPE: Final = (
    "Figure 1 only: logistic regression on MNIST and on IMDB bag-of-words features (the 10,000 "
    "most frequent words). The other experiments (multilayer networks, convolutional networks "
    "and the variational autoencoder) are outside the approved scope."
)
CC4_SCOPE: Final = (
    "Table 6, the 20-layer residual network (ResNet-20, 0.27M parameters) on CIFAR-10 only: "
    "training on the 50k training images and the error on the 10k test images. The other "
    "depths, the plain networks, the 110- and 1202-layer networks, ImageNet and object "
    "detection are outside the approved scope."
)
CC7_SCOPE: Final = (
    "Table 2, the GCN result on Cora only, run through the authors' official PyTorch repository "
    "(tkipf/pygcn, pinned commit, with Cora inside). Citeseer, Pubmed, NELL, the baselines and "
    "the other model variants are outside the approved scope."
)
SCOPES: Final[dict[str, str | None]] = {
    "cc1_mlp": None,
    "cc2_sir": None,
    "cc3_adam": CC3_SCOPE,
    "cc5_fabricated": None,
    "cc5_structural": None,
    "cc4_resnet": CC4_SCOPE,
    "cc7_gcn": CC7_SCOPE,
}


@dataclass(frozen=True)
class ScopeCompute:
    """What the approved scope's runs need, when it differs from the whole paper's class."""

    compute_class: ComputeClass | None = None  # None: the paper's class
    gpu: bool = False
    # Ledger paths that belong to experiments outside the scope (substring match): they are
    # not offered to the Coder, so they cannot block the scoped runs. Shown in the plan.
    exclude_paths: tuple[str, ...] = ()
    # Repository mode: the registered dataset name of the official repository (pinned commit).
    repository: str | None = None


# Stage 6: a scope decides whether its runs use a GPU. CC3's Figure 1 (logistic regression)
# stays on CPU although the whole Adam paper is C2 (Stages 3-5 ran it so).
SCOPE_COMPUTE: Final[dict[str, ScopeCompute]] = {
    CC3_SCOPE: ScopeCompute(gpu=False),
    # ResNet-20 on CIFAR-10 is about an hour of one GPU: C2 (the whole He et al. paper is C4).
    CC4_SCOPE: ScopeCompute(compute_class=ComputeClass.C2, gpu=True, exclude_paths=("imagenet",)),
    # Repository mode (EVALUATION_PLAN v1.8): a small CPU model; datasets other than Cora are out.
    CC7_SCOPE: ScopeCompute(
        compute_class=ComputeClass.C0,
        gpu=False,
        exclude_paths=("citeseer", "pubmed", "nell"),
        repository="pygcn",
    ),
}


def scoped_compute(scope: str | None, paper_class: ComputeClass) -> tuple[ComputeClass, bool]:
    """(compute class, GPU or not) for a Study's runs. Without a scope: GPU from C2 up."""
    rule = SCOPE_COMPUTE.get(scope) if scope else None
    if rule is None:
        return paper_class, paper_class in GPU_CLASSES
    return rule.compute_class or paper_class, rule.gpu


def excluded_by_scope(scope: str | None, path: str) -> bool:
    rule = SCOPE_COMPUTE.get(scope) if scope else None
    return rule is not None and any(part in path.lower() for part in rule.exclude_paths)


def scope_repository(scope: str | None) -> str | None:
    rule = SCOPE_COMPUTE.get(scope) if scope else None
    return rule.repository if rule else None


def scope_rule_name(scope: str | None) -> str | None:
    """Which registered rule an approved scope matched (recorded with the implementation, so a
    scope that matches none is visible instead of silently falling back; review M8)."""
    if not scope:
        return None
    for case, text in SCOPES.items():
        if text == scope:
            return f"{case} ({'rule' if scope in SCOPE_COMPUTE else 'no rule: the paper class'})"
    return "none: this scope matches no registered rule, so the paper's class decides"


# A scope generated when the owner confirms only some of the testable targets: the confirmed
# targets define what runs. It never matches a registered rule, so the paper's class decides the
# compute (the plan then measures the full run with an L1 pilot before it runs; see the planner).
GENERATED_SCOPE_PREFIX: Final = "Targets selected by the user at confirmation: "
NOT_SELECTED: Final = "not selected by the user"


def generated_scope(descriptions: list[str]) -> str:
    """The run scope stored on a Study whose owner confirmed only these targets."""
    listed = "; ".join(sorted(d.strip().rstrip(".") for d in descriptions))
    return (
        f"{GENERATED_SCOPE_PREFIX}{listed}. The other targets of the paper were "
        f"{NOT_SELECTED} and are outside the approved scope."
    )


def is_generated(scope: str | None) -> bool:
    return bool(scope) and str(scope).startswith(GENERATED_SCOPE_PREFIX)
