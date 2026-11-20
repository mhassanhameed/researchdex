"""Security audit L8: `make e5-infer` never overwrites a written result, with or without out=."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.infer_dod import result_path


def test_the_default_folder_of_record_is_refused_when_the_result_exists(tmp_path: Path) -> None:
    (tmp_path / "stage7" / "e5").mkdir(parents=True)
    (tmp_path / "stage7" / "e5" / "s7_sir_01.json").write_text("{}")
    with pytest.raises(SystemExit, match="never overwritten"):
        result_path("s7_sir_01", None, "stage-7", root=tmp_path)
    assert (tmp_path / "stage7" / "e5" / "s7_sir_01.json").read_text() == "{}"


def test_an_explicit_folder_is_refused_too_when_the_result_exists(tmp_path: Path) -> None:
    (tmp_path / "stage7" / "e5_posthoc_v1_12").mkdir(parents=True)
    (tmp_path / "stage7" / "e5_posthoc_v1_12" / "s7_sir_01.json").write_text("{}")
    with pytest.raises(SystemExit, match="never overwritten"):
        result_path("s7_sir_01", "stage7/e5_posthoc_v1_12", "stage-7", root=tmp_path)


def test_a_new_case_or_folder_is_allowed(tmp_path: Path) -> None:
    path = result_path("s7_sir_01", "stage7/e5_new", "stage-7", root=tmp_path)
    assert path == (tmp_path / "stage7" / "e5_new" / "s7_sir_01.json").resolve()
    assert result_path("s7_mlp_01", None, "stage-6", root=tmp_path).parent.name == "stage6"


@pytest.mark.parametrize("folder", ["../outside", "/var/elsewhere", "stage7/../../outside"])
def test_a_folder_outside_eval_results_is_refused(tmp_path: Path, folder: str) -> None:
    root = tmp_path / "results"
    root.mkdir()
    with pytest.raises(SystemExit, match="under eval/results"):
        result_path("c", folder, "stage-7", root=root)


def test_the_real_e5_results_of_record_are_protected() -> None:
    # The v1.10 result of record for both SIR cases exists in the repository.
    with pytest.raises(SystemExit, match="never overwritten"):
        result_path("s7_sir_01", None, "stage-7")
