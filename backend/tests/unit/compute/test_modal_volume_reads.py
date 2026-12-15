"""Dec 2026: one read of a dataset volume could hash differently while nothing changed it, and
runs that finished were failed as "a dataset volume changed during the run"."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from app.compute.backend import DatasetMount
from app.compute.modal_backend import ModalRuntime

GOOD, BAD = "a" * 64, "b" * 64


def _runtime(reads: list[str | None]) -> tuple[ModalRuntime, list[str]]:
    runtime: Any = ModalRuntime.__new__(ModalRuntime)  # no Modal client: _verify is replaced
    runtime._verified = {}
    seen: list[str] = []
    values: Iterator[str | None] = iter(reads)

    async def verify(volume: str) -> str | None:
        seen.append(volume)
        return next(values)

    runtime._verify = verify
    return runtime, seen


def _mount(fp: str = GOOD) -> tuple[DatasetMount, ...]:
    return (DatasetMount(name="cifar10", ref="rdx-data-cifar10", fingerprint=fp),)


async def test_a_matching_read_is_enough() -> None:
    runtime, seen = _runtime([GOOD])
    assert await runtime.unchanged(_mount()) is True
    assert len(seen) == 1


async def test_one_odd_read_after_a_run_is_not_a_change() -> None:
    runtime, _ = _runtime([BAD, GOOD, GOOD])
    assert await runtime.unchanged(_mount()) is True


async def test_two_agreeing_reads_that_differ_are_a_change() -> None:
    runtime, _ = _runtime([BAD, BAD, BAD])
    assert await runtime.unchanged(_mount()) is False


async def test_a_mount_fingerprint_needs_two_agreeing_reads() -> None:
    runtime, seen = _runtime([BAD, GOOD, GOOD])
    assert await runtime._stable("rdx-data-cifar10") == GOOD
    assert len(seen) == 3


async def test_reads_that_never_agree_keep_the_last_one() -> None:
    runtime, _ = _runtime([BAD, GOOD, None])
    assert await runtime._stable("rdx-data-cifar10") is None
