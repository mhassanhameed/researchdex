from __future__ import annotations

import hashlib
import io
import tarfile

import httpx
import pytest

from app.compute.datasets import (
    REGISTRY,
    DatasetError,
    DatasetSpec,
    RemoteFile,
    fetch,
    fingerprint_of_tar,
)

DATA = b"0123456789" * 100


def _spec(checksum: str, algorithm: str = "md5") -> DatasetSpec:
    item = RemoteFile("a.bin", "https://data.example/a.bin", checksum, algorithm)  # type: ignore[arg-type]
    return DatasetSpec("toy", "test source", (item,))


def _client(body: bytes = DATA, status: int = 200) -> httpx.AsyncClient:
    transport = httpx.MockTransport(lambda request: httpx.Response(status, content=body))
    return httpx.AsyncClient(transport=transport)


async def test_a_matching_download_is_packed_with_a_fingerprint() -> None:
    async with _client() as http:
        prepared = await fetch(_spec(hashlib.md5(DATA).hexdigest()), http)  # noqa: S324
    assert prepared.files == {"a.bin": hashlib.sha256(DATA).hexdigest()}
    assert prepared.record()["source"] == "test source"
    # Reading the volume back (its tar has an "mnt/" prefix) gives the same fingerprint.
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        info = tarfile.TarInfo("mnt/a.bin")
        info.size = len(DATA)
        archive.addfile(info, io.BytesIO(DATA))
    assert fingerprint_of_tar(buffer.getvalue()) == prepared.fingerprint


async def test_a_mismatched_download_is_refused() -> None:
    async with _client(body=b"tampered") as http:
        with pytest.raises(DatasetError, match="checksum mismatch"):
            await fetch(_spec(hashlib.md5(DATA).hexdigest()), http)  # noqa: S324


async def test_an_http_error_is_refused() -> None:
    async with _client(status=404) as http:
        with pytest.raises(DatasetError, match="HTTP 404"):
            await fetch(_spec("x"), http)


def test_the_registry_pins_every_remote_file() -> None:
    assert REGISTRY["sklearn_digits"].bundled
    for spec in REGISTRY.values():
        for item in spec.files:
            assert item.url.startswith("https://")
            assert len(item.checksum) == {"md5": 32, "sha256": 64}[item.algorithm]
