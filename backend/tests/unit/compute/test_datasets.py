from __future__ import annotations

import hashlib
import io
import json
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


# ---------------------------------------------------------------- Stage 6: cache and offers
async def test_a_verified_local_copy_is_used_and_a_damaged_one_ignored(tmp_path) -> None:  # type: ignore[no-untyped-def]
    spec = _spec(hashlib.sha256(DATA).hexdigest(), "sha256")
    (tmp_path / "toy").mkdir()
    (tmp_path / "toy" / "a.bin").write_bytes(DATA)

    def refuse(request: httpx.Request) -> httpx.Response:
        raise AssertionError("the network was used although a verified copy exists")

    async with httpx.AsyncClient(transport=httpx.MockTransport(refuse)) as http:
        prepared = await fetch(spec, http, cache=tmp_path)
    assert prepared.files == {"a.bin": hashlib.sha256(DATA).hexdigest()}
    (tmp_path / "toy" / "a.bin").write_bytes(b"damaged")  # never trusted: the pinned URL wins
    async with _client() as http:
        again = await fetch(spec, http, cache=tmp_path)
    assert again.fingerprint == prepared.fingerprint


def test_large_datasets_are_offered_only_when_the_paper_or_scope_names_them() -> None:
    from app.codegen.service import dataset_choices

    assert "cifar10" in dataset_choices()  # what may be mounted: everything
    assert "cifar10" not in dataset_choices({"datasets": ["MNIST"]})
    assert "cifar10" in dataset_choices({"datasets": ["CIFAR-10 (50k train)"]})
    scoped = dataset_choices({"datasets": ["CIFAR-10"]}, "Figure 1 only: MNIST and IMDB")
    assert "cifar10" not in scoped and "mnist" in scoped
    assert REGISTRY["cifar10"].files[0].checksum.startswith("6d958be0")


def test_cora_is_offered_by_name_and_never_twice_beside_its_repository() -> None:
    """Dec 2026: a GCN Study had no experiment, because Cora was prepared only as the `pygcn`
    repository and the Coder was told that digits, MNIST and IMDB were all there was."""
    from app.codegen.service import dataset_choices

    paper = {"datasets": ["Citeseer, Cora, Pubmed citation networks"]}
    assert "cora" in dataset_choices(paper) and "pygcn" not in dataset_choices(paper)
    assert "cora" not in dataset_choices({"datasets": ["we decorate a large corpora"]})
    scope = "the GCN result on Cora, run through tkipf/pygcn"
    assert "cora" not in dataset_choices(paper, scope, repository="pygcn")
    assert "pygcn" in dataset_choices(paper, scope, repository="pygcn")


def test_a_dataset_is_named_by_whole_words_only() -> None:
    from app.compute.datasets import prepared_in

    assert prepared_in("Citeseer, Cora and Pubmed") == ("cora",)
    assert prepared_in("CIFAR-100 images") == ()
    assert prepared_in("CIFAR-10 and the MNIST digits") == ("cifar10", "mnist")
    assert prepared_in("WMT 2014 English-German") == ()


def test_the_cora_volume_holds_only_its_two_files_and_has_its_own_name() -> None:
    from app.compute.data_service import volume_name
    from app.compute.datasets import _subfolder

    cora, repository = REGISTRY["cora"], REGISTRY["pygcn"]
    files = {"data/cora/cora.content": b"a", "data/cora/cora.cites": b"b", "pygcn/train.py": b"c"}
    assert _subfolder(cora, files) == {"cora.content": b"a", "cora.cites": b"b"}
    assert _subfolder(repository, files) == files
    with pytest.raises(DatasetError, match="no 'data/cora' folder"):
        _subfolder(cora, {"pygcn/train.py": b"c"})
    assert volume_name(cora) != volume_name(repository)
    # Volumes made before subfolders existed keep their names, so nothing is uploaded again.
    assert volume_name(repository) == "rdx-data-pygcn-" + _pins(repository)
    assert "Planetoid" in cora.split and "Planetoid" in cora.split_difference


def _pins(spec: DatasetSpec) -> str:
    pins = json.dumps([(f.url, f.checksum) for f in spec.files])
    return hashlib.sha256(pins.encode()).hexdigest()[:12]


async def test_cora_unpacks_from_the_verified_cache_as_described() -> None:
    from app.compute.datasets import LOCAL_CACHE

    spec = REGISTRY["cora"]
    if not (LOCAL_CACHE / "pygcn" / spec.files[0].name).is_file():
        pytest.skip("the verified pygcn tarball is not in library/cache (a network fetch)")
    body = (LOCAL_CACHE / "pygcn" / spec.files[0].name).read_bytes()
    async with _client(body=body) as http:
        prepared = await fetch(spec, http, cache=None)
    assert set(prepared.files) == {"README", "cora.cites", "cora.content"}
    with tarfile.open(fileobj=io.BytesIO(prepared.payload)) as archive:
        content = archive.extractfile("cora.content")
        cites = archive.extractfile("cora.cites")
        assert content is not None and cites is not None
        rows = content.read().decode().splitlines()
        links = cites.read().decode().splitlines()
    assert len(rows) == 2708 and len(links) == 5429
    assert {len(row.split("\t")) for row in rows} == {1 + 1433 + 1}


def _tar(entries: list[tuple[str, bytes | None, str]]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, data, kind in entries:
            info = tarfile.TarInfo(name)
            if kind == "dir":
                info.type = tarfile.DIRTYPE
                archive.addfile(info)
            elif kind == "link":
                info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
                archive.addfile(info)
            else:
                info.size = len(data or b"")
                archive.addfile(info, io.BytesIO(data or b""))
    return buffer.getvalue()


def test_a_repository_tarball_is_unpacked_without_its_top_folder() -> None:
    from app.compute.datasets import unpack_repository

    files = unpack_repository(
        _tar(
            [
                ("repo-abc/", None, "dir"),
                ("repo-abc/pkg/models.py", b"x = 1\n", "file"),
                ("repo-abc/README.md", b"hello", "file"),
            ]
        )
    )
    assert files == {"pkg/models.py": b"x = 1\n", "README.md": b"hello"}


@pytest.mark.parametrize(
    "entry",
    [
        ("repo-abc/link", None, "link"),
        ("repo-abc/../escape.py", b"x", "file"),
        ("/abs.py", b"x", "file"),
    ],
)
def test_links_and_escaping_paths_in_a_repository_are_refused(entry) -> None:  # type: ignore[no-untyped-def]
    from app.compute.datasets import unpack_repository

    with pytest.raises(DatasetError):
        unpack_repository(_tar([entry]))


async def test_pygcn_is_pinned_and_unpacks_from_the_verified_cache() -> None:
    from app.codegen.service import repository_text
    from app.compute.datasets import LOCAL_CACHE

    spec = REGISTRY["pygcn"]
    assert spec.unpack and spec.files[0].url.endswith("1600b5b748b3976413d1e307540ccc62605b4d6d")
    if not (LOCAL_CACHE / "pygcn" / spec.files[0].name).is_file():
        pytest.skip("the verified pygcn tarball is not in library/cache (a network fetch)")
    async with _client(body=b"never used") as http:
        prepared = await fetch(spec, http)
    assert "pygcn/models.py" in prepared.files and "data/cora/cora.content" in prepared.files
    name, text = repository_text(
        "pygcn",
        {"README.md": b"This is not intended for reproduction of the results.", "a.py": b""},
    )
    assert name == "pygcn" and "not intended for reproduction" in text and "a.py (0 bytes)" in text
