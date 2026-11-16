"""Every S3 operation ResearchDex relies on, against the real local S3 server.

Delete and presigned GET are not on `ArtifactStore` yet, so those use a raw client: this
suite checks the service, and production R2 offers the same operations.
"""

from __future__ import annotations

import io
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

import aioboto3
import httpx
import pytest
from aiobotocore.config import AioConfig
from botocore.exceptions import ClientError

from app.core.artifacts import S3ArtifactStore
from app.core.config import Settings
from app.core.errors import NotFoundError, UpstreamError
from tests.integration_support import unavailable

pytestmark = pytest.mark.integration

BUCKET = "researchdex-test"
PDF = b"%PDF-1.7\nhello\n"
MIB = 1024 * 1024


def _key() -> str:
    return f"tests/{uuid4()}.pdf"


@pytest.fixture
async def s3_settings(integration_settings: Settings) -> Settings:
    settings = integration_settings.model_copy(update={"s3_bucket": BUCKET})
    try:
        await S3ArtifactStore(settings).ensure_bucket()
    except UpstreamError:
        unavailable(f"S3 server not reachable at {settings.s3_endpoint_url}")
    return settings


@pytest.fixture
def store(s3_settings: Settings) -> S3ArtifactStore:
    return S3ArtifactStore(s3_settings)


def _raw_client(settings: Settings, *, secret: str | None = None) -> Any:
    return aioboto3.Session().client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=secret or settings.s3_secret_key.get_secret_value(),
        region_name=settings.s3_region,
        config=AioConfig(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


@pytest.fixture
async def s3(s3_settings: Settings) -> AsyncIterator[Any]:
    async with _raw_client(s3_settings) as client:
        yield client


async def test_ensure_bucket_can_be_repeated(store: S3ArtifactStore) -> None:
    await store.ensure_bucket()


async def test_put_get_and_head(store: S3ArtifactStore, s3: Any) -> None:
    key = _key()
    assert not await store.exists(key)
    await store.put_file(key, io.BytesIO(PDF), content_type="application/pdf")
    assert await store.exists(key)
    assert await store.get_bytes(key) == PDF
    head = await s3.head_object(Bucket=BUCKET, Key=key)
    assert head["ContentLength"] == len(PDF)
    assert head["ContentType"] == "application/pdf"


async def test_get_of_a_missing_key_is_not_found(store: S3ArtifactStore) -> None:
    with pytest.raises(NotFoundError):
        await store.get_bytes(_key())


async def test_delete(store: S3ArtifactStore, s3: Any) -> None:
    key = _key()
    await store.put_file(key, io.BytesIO(PDF), content_type="application/pdf")
    await s3.delete_object(Bucket=BUCKET, Key=key)
    assert not await store.exists(key)
    with pytest.raises(NotFoundError):
        await store.get_bytes(key)


async def test_large_put_goes_through_multipart_and_round_trips(
    store: S3ArtifactStore, s3: Any
) -> None:
    key = _key()
    body = PDF + bytes(range(256)) * (20 * MIB // 256)  # above boto's 8 MiB multipart threshold
    await store.put_file(key, io.BytesIO(body), content_type="application/pdf")
    head = await s3.head_object(Bucket=BUCKET, Key=key)
    assert "-" in head["ETag"], "expected a multipart ETag (<hash>-<parts>)"
    assert await store.get_bytes(key) == body


async def test_explicit_multipart_upload_assembles_parts_in_order(s3: Any) -> None:
    key = _key()
    first, second = b"a" * (5 * MIB), b"tail"
    upload = await s3.create_multipart_upload(Bucket=BUCKET, Key=key)
    upload_id = upload["UploadId"]
    parts = []
    for number, chunk in enumerate((first, second), start=1):
        part = await s3.upload_part(
            Bucket=BUCKET, Key=key, UploadId=upload_id, PartNumber=number, Body=chunk
        )
        parts.append({"ETag": part["ETag"], "PartNumber": number})
    await s3.complete_multipart_upload(
        Bucket=BUCKET, Key=key, UploadId=upload_id, MultipartUpload={"Parts": parts}
    )
    response = await s3.get_object(Bucket=BUCKET, Key=key)
    async with response["Body"] as stream:
        assert await stream.read() == first + second


async def test_aborted_multipart_upload_leaves_no_object(store: S3ArtifactStore, s3: Any) -> None:
    key = _key()
    upload = await s3.create_multipart_upload(Bucket=BUCKET, Key=key)
    await s3.abort_multipart_upload(Bucket=BUCKET, Key=key, UploadId=upload["UploadId"])
    assert not await store.exists(key)


async def test_presigned_get_works_without_credentials(store: S3ArtifactStore, s3: Any) -> None:
    key = _key()
    await store.put_file(key, io.BytesIO(PDF), content_type="application/pdf")
    url = await s3.generate_presigned_url(
        "get_object", Params={"Bucket": BUCKET, "Key": key}, ExpiresIn=60
    )
    async with httpx.AsyncClient() as http:
        response = await http.get(url)
    assert response.status_code == 200
    assert response.content == PDF


async def test_tampered_presigned_url_is_refused(store: S3ArtifactStore, s3: Any) -> None:
    key, other = _key(), _key()
    await store.put_file(key, io.BytesIO(PDF), content_type="application/pdf")
    await store.put_file(other, io.BytesIO(PDF), content_type="application/pdf")
    url = await s3.generate_presigned_url(
        "get_object", Params={"Bucket": BUCKET, "Key": key}, ExpiresIn=60
    )
    async with httpx.AsyncClient() as http:
        response = await http.get(url.replace(key, other))
    assert response.status_code == 403


async def test_unsigned_get_is_refused(store: S3ArtifactStore, s3_settings: Settings) -> None:
    key = _key()
    await store.put_file(key, io.BytesIO(PDF), content_type="application/pdf")
    async with httpx.AsyncClient() as http:
        response = await http.get(f"{s3_settings.s3_endpoint_url}/{BUCKET}/{key}")
    assert response.status_code == 403


async def test_wrong_secret_is_refused(s3_settings: Settings) -> None:
    async with _raw_client(s3_settings, secret="not-the-secret") as bad:
        with pytest.raises(ClientError):
            await bad.put_object(Bucket=BUCKET, Key=_key(), Body=PDF)


async def test_list_objects_gives_every_key_with_size_and_etag(store: S3ArtifactStore) -> None:
    """Stage 7: the backup's object listing, which the restore drill compares against."""
    import hashlib
    import io

    for key, body in (("b/two", b"22"), ("a/one", b"1"), ("c", b"")):
        await store.put_file(key, io.BytesIO(body), content_type="application/octet-stream")
    rows = await store.list_objects()
    assert [r[0] for r in rows] == sorted(r[0] for r in rows)
    mine = {k: (size, etag) for k, size, etag in rows if k in {"a/one", "b/two", "c"}}
    assert mine == {
        "a/one": (1, hashlib.md5(b"1").hexdigest()),  # noqa: S324 (S3 ETag of a single part)
        "b/two": (2, hashlib.md5(b"22").hexdigest()),  # noqa: S324
        "c": (0, hashlib.md5(b"").hexdigest()),  # noqa: S324
    }
