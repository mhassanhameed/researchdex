"""Named values that a ledger alternative can be read into, and that generated code must implement.

A paper (or the Extractor's alternative) often names an implementation detail in a phrase, such as
"sklearn MLP default Glorot uniform". Code reads such a phrase into one canonical token only when it
names exactly one entry; anything ambiguous stays unreadable. Reading never changes a label: the
value stays ASSUMED (Stage 5, Slice 0).
"""

from __future__ import annotations

import re
from typing import Final

# token -> what the generated code must do for it (shown to the Coder).
INIT_SCHEMES: Final[dict[str, str]] = {
    "glorot_uniform": (
        "Glorot/Xavier uniform as scikit-learn's MLPClassifier does it: for each layer, weights "
        "AND biases drawn from U(-b, b), b = sqrt(6 / (fan_in + fan_out))"
    ),
    "glorot_normal": (
        "Glorot/Xavier normal weights, std = sqrt(2 / (fan_in + fan_out)), zero biases"
    ),
    "kaiming_uniform": "He/Kaiming uniform weights for ReLU, b = sqrt(6 / fan_in), zero biases",
    "kaiming_normal": "He/Kaiming normal weights for ReLU, std = sqrt(2 / fan_in), zero biases",
    "pytorch_default": "the framework's own default initialisation, unchanged",
}

_FAMILIES: Final = {
    "glorot": re.compile(r"\b(glorot|xavier)\b"),
    "kaiming": re.compile(r"\b(kaiming|he)\b"),
}
_SHAPES: Final = {
    "uniform": re.compile(r"\buniform\b"),
    "normal": re.compile(r"\b(normal|gaussian)\b"),
}
_PYTORCH_DEFAULT: Final = re.compile(
    r"\b(pytorch|torch)\b.*\bdefault\b|\bdefault\b.*\b(pytorch|torch)\b"
)
_INIT_PATH: Final = re.compile(r"(^|[._])(init|initialization|initialisation)\w*($|[._])")


def is_init_path(path: str) -> bool:
    return bool(_INIT_PATH.search(path.lower()))


def read_init_scheme(text: str) -> str | None:
    """The one scheme a phrase names, or None if it names none or several."""
    lowered = text.lower()
    families = [name for name, pattern in _FAMILIES.items() if pattern.search(lowered)]
    shapes = [name for name, pattern in _SHAPES.items() if pattern.search(lowered)]
    if len(families) == 1 and len(shapes) == 1:
        return f"{families[0]}_{shapes[0]}"
    if not families and not shapes and _PYTORCH_DEFAULT.search(lowered):
        return "pytorch_default"
    return None
