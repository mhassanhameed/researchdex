"""Run scopes approved by the user (Stage 3 plan). A Study's `run_scope` must hold this exact text
for its Coder conversation to replay, because the scope is part of the recorded opening."""

from __future__ import annotations

from typing import Final

CC3_SCOPE: Final = (
    "Figure 1 only: logistic regression on MNIST and on IMDB bag-of-words features (the 10,000 "
    "most frequent words). The other experiments (multilayer networks, convolutional networks "
    "and the variational autoencoder) are outside the approved scope."
)
SCOPES: Final[dict[str, str | None]] = {
    "cc1_mlp": None,
    "cc2_sir": None,
    "cc3_adam": CC3_SCOPE,
    "cc5_fabricated": None,
    "cc5_structural": None,
}
