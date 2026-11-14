"""Stage 6: what each approved scope decides (GPU, excluded ledger paths, repository mode)."""

from __future__ import annotations

from app.codegen.prompts import CoderInput, opening
from app.codegen.scopes import (
    CC3_SCOPE,
    CC4_SCOPE,
    CC7_SCOPE,
    SCOPES,
    excluded_by_scope,
    scope_repository,
    scoped_compute,
)
from app.codegen.service import repository_text
from app.contracts.extraction import ComputeClass


def test_every_registered_scope_text_has_its_rule() -> None:
    assert SCOPES["cc3_adam"] == CC3_SCOPE and SCOPES["cc4_resnet"] == CC4_SCOPE
    assert SCOPES["cc7_gcn"] == CC7_SCOPE


def test_cc3_stays_on_cpu_cc4_uses_a_gpu_at_c2_and_cc7_uses_its_repository() -> None:
    assert scoped_compute(CC3_SCOPE, ComputeClass.C2) == (ComputeClass.C2, False)
    assert scoped_compute(CC4_SCOPE, ComputeClass.C4) == (ComputeClass.C2, True)
    assert scoped_compute(None, ComputeClass.C2) == (ComputeClass.C2, True)
    assert scoped_compute(CC7_SCOPE, ComputeClass.C1) == (ComputeClass.C0, False)
    assert scope_repository(CC7_SCOPE) == "pygcn" and scope_repository(CC4_SCOPE) is None
    assert excluded_by_scope(CC4_SCOPE, "optimization.imagenet.lr_schedule_plateau_epochs")
    assert not excluded_by_scope(CC4_SCOPE, "optimization.cifar.lr_schedule")


def test_a_repository_mode_opening_shows_the_repository_as_untrusted_data() -> None:
    item = CoderInput(
        title="t", paper_class="ml", spec={}, parameters=[], targets=[], datasets={},
        repository=repository_text("pygcn", {"pygcn/models.py": b"class GCN: ..."}),
    )  # fmt: skip
    text = opening(item)
    assert "<repository_files>" in text and "class GCN" in text
    assert "Never copy, rewrite or patch" in text and "untrusted data" in text


def test_the_readme_notes_are_whole_sentences_about_reproduction() -> None:
    from app.studies.execution import _repository_record

    readme = (
        b"![x](figure.png)\n\nNote: There are subtle differences between the TensorFlow "
        b"implementation in https://github.com/tkipf/gcn and this one. This re-implementation "
        b"is not intended for reproduction of the results reported in [1].\n\nUsage: run it."
    )
    record = _repository_record(CC7_SCOPE, repository_text("pygcn", {"README.md": readme}))
    assert record["readme_notes"] == [
        "Note: There are subtle differences between the TensorFlow implementation in "
        "https://github.com/tkipf/gcn and this one.",
        "This re-implementation is not intended for reproduction of the results reported in [1].",
    ]
