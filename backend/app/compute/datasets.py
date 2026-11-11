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
"""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from dataclasses import dataclass
from typing import Final, Literal

import httpx

from app.core.errors import AppError

MAX_DOWNLOAD: Final = 200 * 2**20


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


_MNIST = "https://ossci-datasets.s3.amazonaws.com/mnist/"
REGISTRY: Final[dict[str, DatasetSpec]] = {
    "sklearn_digits": DatasetSpec(
        "sklearn_digits", "bundled with scikit-learn 1.9.1 in rdx-base-cpu", (), bundled=True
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
    ),
}
ALIASES: Final = {"digits": "sklearn_digits", "mnist": "mnist", "imdb": "imdb"}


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


async def fetch(spec: DatasetSpec, http: httpx.AsyncClient) -> PreparedDataset:
    """Download, verify and pack one dataset. Trusted prepare phase only."""
    files: dict[str, bytes] = {}
    for item in spec.files:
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
    return pack(spec, files)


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
