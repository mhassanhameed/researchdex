from __future__ import annotations

import pytest

from app.compute.environments import (
    allowlisted,
    base_packages,
    check_requirements,
    derived_dockerfile,
    lock_hash,
    parse_freeze,
)


def test_the_base_lock_and_allowlist_load() -> None:
    base = base_packages()
    assert {"numpy", "scipy", "scikit-learn", "pandas", "torch", "pydantic"} <= set(base)
    assert base["torch"].endswith("+cpu")
    assert "matplotlib" in allowlisted()


def test_base_packages_are_accepted_without_a_new_environment() -> None:
    result = check_requirements(["numpy", "scikit-learn>=1.0", "torch"])
    assert not result.needs_approval and result.extra == ()
    assert result.in_base == ("numpy", "scikit-learn", "torch")


def test_allowlisted_packages_must_be_resolved() -> None:
    result = check_requirements(["matplotlib"])
    assert not result.needs_approval
    assert [r.name for r in result.extra] == ["matplotlib"]


@pytest.mark.parametrize(
    ("requirement", "looks_like"),
    [("numpyy", "numpy"), ("scikit-lern", "scikit-learn"), ("pandsa", "pandas"),
     ("torchh", "torch")],
)  # fmt: skip
def test_a_typosquat_looking_name_is_refused(requirement: str, looks_like: str) -> None:
    result = check_requirements([requirement])
    assert result.needs_approval and result.extra == ()
    refusal = result.refused[0]
    assert refusal.name == requirement and refusal.source == "pypi"
    assert f"looks like {looks_like!r}" in refusal.reason


def test_an_unknown_package_is_refused_even_if_a_wheel_exists() -> None:
    result = check_requirements(["requests==2.32.0"])
    assert result.refused[0].name == "requests"
    assert result.refused[0].version == "==2.32.0"


@pytest.mark.parametrize(
    "requirement",
    [
        "numpy @ https://evil.example/numpy-9.whl",
        "pkg @ git+https://github.com/x/y",
        "--extra-index-url https://evil.example/simple",
        "-e .",
        "not a requirement!!",
    ],
)
def test_urls_options_and_garbage_need_approval(requirement: str) -> None:
    assert check_requirements([requirement]).needs_approval


def test_a_version_that_conflicts_with_the_base_image_is_refused() -> None:
    result = check_requirements(["numpy<1.0"])
    assert result.needs_approval and "conflicts" in result.refused[0].reason


def test_the_derived_build_copies_and_runs_no_experiment_code() -> None:
    text = derived_dockerfile("rdx-base-cpu:dev").lower()
    assert "bundle" not in text and "experiment" not in text and " /rdx" not in text
    assert "--require-hashes" in text and "--only-binary :all:" in text
    assert text.rstrip().splitlines()[-1] == "user 65534:65534"


def test_lock_hash_changes_with_either_lock() -> None:
    assert lock_hash("a") == lock_hash("a")
    assert lock_hash("a") != lock_hash("b") != lock_hash("a", "x")


def test_freeze_output_is_parsed_and_sorted() -> None:
    assert parse_freeze("Torch==2.1+cpu\nnumpy==2.0\n-e foo\n") == [
        {"name": "numpy", "version": "2.0"},
        {"name": "torch", "version": "2.1+cpu"},
    ]


def test_extras_need_approval() -> None:
    result = check_requirements(["matplotlib[dev]"])
    assert result.needs_approval and "extras" in result.refused[0].reason


def test_transitive_dependencies_outside_the_lists_are_reported() -> None:
    from app.compute.environments import unreviewed_in_lock

    lock = (
        "matplotlib==3.10.0 \\\n    --hash=sha256:aa\n"
        "evilpkg==1.0 \\\n    --hash=sha256:bb\npillow==11.0\n"
    )
    assert unreviewed_in_lock(lock) == ["evilpkg"]
