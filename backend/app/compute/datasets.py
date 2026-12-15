"""Dataset registry and adapters (blueprint §9.5, prepare phase: trusted code, network allowed).

Each dataset has pinned URLs and a checksum published by a third party (torchvision for MNIST,
Keras for IMDB). A download that does not match is refused. The fingerprint stored on every run is
the SHA-256 over the files' names and SHA-256s, so a changed file always changes the cache key.

Sources, stated on every run record:
- `mnist`: the PyTorch mirror of LeCun's files, pinned by SHA-256 (measured on 2026-11-11; the
  files matched torchvision's published MD5s when they were measured).
- `imdb`: Keras's `imdb.npz`: the same 50,000 Stanford reviews, already tokenised, with words ranked
  by frequency (index 1 = most frequent). The Stanford host was unreachable when this was built,
  and this form serves the Adam paper's "10,000 most frequent words" directly. The tokenisation is
  Keras's, which is a documented preprocessing difference.
- `sklearn_digits`: bundled inside scikit-learn in the base image; nothing to fetch.
- `cifar10`: Krizhevsky's CIFAR-10 "python version" tarball from the author's site, pinned by
  SHA-256 (measured on 2026-11-13; its MD5 matched torchvision's published c58f3010...349a). The
  run reads the tarball itself (torchvision's CIFAR10 class or pickle), never the network.

The author's host is slow (about 200 KB/s), so the prepare phase first looks in a local cache of
files it already verified (`library/cache/datasets/<name>/`); a cached file is used only when it
matches the same pinned checksum, so the cache can never change what a run sees.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import tarfile
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

import httpx

from app.core.errors import AppError

MAX_DOWNLOAD: Final = 200 * 2**20
LOCAL_CACHE: Final = Path(__file__).resolve().parents[3] / "library" / "cache" / "datasets"


@dataclass(frozen=True)
class RemoteFile:
    name: str
    url: str
    checksum: str
    algorithm: Literal["md5", "sha256"]


@dataclass(frozen=True)
class DatasetSpec:
    name: str
    source: str
    files: tuple[RemoteFile, ...]
    bundled: bool = False
    # Large datasets (slow to prepare) are offered to the Coder only when the paper's method
    # spec names one of `names`; small ones are always offered (Stage 6).
    offer_when_named: tuple[str, ...] = ()
    # Stage 6 repository mode: the one file is a source tarball of an official repository at a
    # pinned commit; it is unpacked (regular files only) into the read-only volume.
    unpack: bool = False
    # What ctx.dataset(name) holds and how to read it, told to the Coder. Without it, a run was
    # spent finding out that CIFAR-10 is one packed tarball (Dec 2026).
    layout: str = ""


_MNIST = "https://ossci-datasets.s3.amazonaws.com/mnist/"
REGISTRY: Final[dict[str, DatasetSpec]] = {
    "sklearn_digits": DatasetSpec(
        "sklearn_digits",
        "bundled with scikit-learn 1.9.1 in rdx-base-cpu",
        (),
        bundled=True,
        layout="no folder: never call ctx.dataset for it, call sklearn.datasets.load_digits()",
    ),
    "mnist": DatasetSpec(
        "mnist",
        "LeCun MNIST via the PyTorch mirror (SHA-256 pinned; matched torchvision MD5s)",
        (
            RemoteFile(
                "train-images-idx3-ubyte.gz",
                _MNIST + "train-images-idx3-ubyte.gz",
                "440fcabf73cc546fa21475e81ea370265605f56be210a4024d2ca8f203523609",
                "sha256",
            ),
            RemoteFile(
                "train-labels-idx1-ubyte.gz",
                _MNIST + "train-labels-idx1-ubyte.gz",
                "3552534a0a558bbed6aed32b30c495cca23d567ec52cac8be1a0730e8010255c",
                "sha256",
            ),
            RemoteFile(
                "t10k-images-idx3-ubyte.gz",
                _MNIST + "t10k-images-idx3-ubyte.gz",
                "8d422c7b0a1c1c79245a5bcf07fe86e33eeafee792b84584aec276f5a2dbc4e6",
                "sha256",
            ),
            RemoteFile(
                "t10k-labels-idx1-ubyte.gz",
                _MNIST + "t10k-labels-idx1-ubyte.gz",
                "f7ae60f92e00ec6debd23a6088c31dbd2371eca3ffa0defaefb259924204aec6",
                "sha256",
            ),
        ),
        layout="the four gzip files, not unpacked: train-images-idx3-ubyte.gz, "
        "train-labels-idx1-ubyte.gz, t10k-images-idx3-ubyte.gz, t10k-labels-idx1-ubyte.gz; read "
        "them with gzip.open (IDX header: 16 bytes for images, 8 for labels)",
    ),
    "cifar10": DatasetSpec(
        "cifar10",
        "CIFAR-10 python version from www.cs.toronto.edu/~kriz (SHA-256 pinned; matched "
        "torchvision's MD5)",
        (
            RemoteFile(
                "cifar-10-python.tar.gz",
                "https://www.cs.toronto.edu/~kriz/cifar-10-python.tar.gz",
                "6d958be074577803d12ecdefd02955f39262c83c16fe9348329d7fe0b5c001ce",
                "sha256",
            ),
        ),
        offer_when_named=("cifar-10", "cifar10"),
        layout="one file, cifar-10-python.tar.gz, NOT unpacked. The folder is read-only: read the "
        "members in memory with tarfile.open(path, 'r:gz') and extractfile. Members: "
        "cifar-10-batches-py/data_batch_1 to data_batch_5 and cifar-10-batches-py/test_batch, "
        "each a pickle (encoding='bytes') with b'data' (10000 x 3072 uint8, channels first) and "
        "b'labels' (a list)",
    ),
    # Repository mode (Stage 6, EVALUATION_PLAN v1.8): the authors' PyTorch code for Kipf &
    # Welling (2017), with Cora inside. Never built or installed: imported in the sandbox only.
    "pygcn": DatasetSpec(
        "pygcn",
        "github.com/tkipf/pygcn at commit 1600b5b748b3976413d1e307540ccc62605b4d6d (official "
        "repository; its README says it is not intended to reproduce the paper's results)",
        (
            RemoteFile(
                "pygcn-1600b5b7.tar.gz",
                "https://codeload.github.com/tkipf/pygcn/tar.gz/"
                "1600b5b748b3976413d1e307540ccc62605b4d6d",
                "f5fc0533158f59e07c2ba3ad2eb377366b877f3bbb1ae0d626d8320c1852ba0e",
                "sha256",
            ),
        ),
        offer_when_named=("pygcn",),
        unpack=True,
    ),
    "imdb": DatasetSpec(
        "imdb",
        "Stanford IMDB reviews as Keras imdb.npz (pre-tokenised, words ranked by frequency)",
        (
            RemoteFile(
                "imdb.npz",
                "https://storage.googleapis.com/tensorflow/tf-keras-datasets/imdb.npz",
                "69664113be75683a8fe16e3ed0ab59fda8886cb3cd7ada244f7d9544e4676b9f",
                "sha256",
            ),
        ),
        layout="one file, imdb.npz: np.load(path, allow_pickle=True) with x_train, y_train, "
        "x_test, y_test; each x is an object array of lists of word ranks (1 = most frequent)",
    ),
}
ALIASES: Final = {
    "digits": "sklearn_digits",
    "mnist": "mnist",
    "imdb": "imdb",
    "cifar10": "cifar10",
    "cifar-10": "cifar10",
    "pygcn": "pygcn",
}
MAX_REPO_FILES: Final = 2000
MAX_REPO_BYTES: Final = 100 * 2**20


class DatasetError(AppError):
    code = "dataset"


@dataclass(frozen=True)
class PreparedDataset:
    name: str
    source: str
    files: dict[str, str]  # file name -> sha256
    fingerprint: str
    payload: bytes  # a tar of the files, for a read-only dataset volume

    def record(self) -> dict[str, object]:
        """What a run record stores about this dataset (§9.4)."""
        return {"source": self.source, "files": self.files, "fingerprint": self.fingerprint}


def fingerprint(files: dict[str, str]) -> str:
    return hashlib.sha256(json.dumps(sorted(files.items())).encode()).hexdigest()


def _verify(item: RemoteFile, data: bytes) -> None:
    digest = hashlib.new(item.algorithm, data).hexdigest()
    if digest != item.checksum:
        raise DatasetError(f"{item.name}: checksum mismatch ({item.algorithm} {digest})")


async def fetch(
    spec: DatasetSpec, http: httpx.AsyncClient, *, cache: Path | None = LOCAL_CACHE
) -> PreparedDataset:
    """Download (or read a verified local copy), verify and pack one dataset. Trusted only."""
    files: dict[str, bytes] = {}
    for item in spec.files:
        local = cache / spec.name / item.name if cache is not None else None
        cached = await asyncio.to_thread(_cached, local, item) if local is not None else None
        if cached is not None:
            files[item.name] = cached
            continue
        async with http.stream("GET", item.url, follow_redirects=True) as response:
            if response.status_code != 200:
                raise DatasetError(f"{item.name}: HTTP {response.status_code}")
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > MAX_DOWNLOAD:
                    raise DatasetError(f"{item.name}: larger than {MAX_DOWNLOAD} bytes")
        data = bytes(body)
        _verify(item, data)
        files[item.name] = data
    if spec.unpack:
        files = await asyncio.to_thread(unpack_repository, b"".join(files.values()))
    return await asyncio.to_thread(pack, spec, files)


def _cached(local: Path, item: RemoteFile) -> bytes | None:
    """A verified local copy, or None (a stale or damaged copy is ignored, never trusted)."""
    if not local.is_file() or local.stat().st_size > MAX_DOWNLOAD:
        return None
    data = local.read_bytes()
    try:
        _verify(item, data)
    except DatasetError:
        return None
    return data


def unpack_repository(archive: bytes) -> dict[str, bytes]:
    """A repository source tarball's regular files, without its top folder. Trusted prepare.

    Links, devices, absolute or `..` paths are refused; caps on count and size. Nothing in it is
    executed: the files are only copied into a read-only volume."""
    files: dict[str, bytes] = {}
    total = 0
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as source:
        for member in source.getmembers():
            if member.isdir():
                continue
            if not member.isfile():
                raise DatasetError(f"repository: {member.name!r} is not a regular file")
            parts = member.name.split("/")[1:]  # strip "<repo>-<commit>/"
            if not parts or member.name.startswith("/") or ".." in parts or "" in parts:
                raise DatasetError(f"repository: unsafe path {member.name!r}")
            handle = source.extractfile(member)
            data = handle.read() if handle is not None else b""
            total += len(data)
            if len(files) >= MAX_REPO_FILES or total > MAX_REPO_BYTES:
                raise DatasetError("repository: too many files or too large")
            files["/".join(parts)] = data
    return files


def pack(spec: DatasetSpec, files: dict[str, bytes]) -> PreparedDataset:
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name in sorted(files):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(files[name]), 0o444
            archive.addfile(info, io.BytesIO(files[name]))
    return PreparedDataset(spec.name, spec.source, hashes, fingerprint(hashes), buffer.getvalue())


def fingerprint_of_tar(payload: bytes) -> str:
    """Re-hash a dataset volume's contents (read back after a run) to prove it is unchanged."""
    hashes: dict[str, str] = {}
    with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
        for member in archive:
            if member.isfile():
                handle = archive.extractfile(member)
                name = member.name.split("/", 1)[-1] if "/" in member.name else member.name
                if handle is not None:
                    hashes[name] = hashlib.sha256(handle.read()).hexdigest()
    return fingerprint(hashes)
