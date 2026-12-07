"""Where PDFs and other binary artifacts live: anything speaking the S3 API.

Domain code depends on the `ArtifactStore` protocol only, so the local S3 server can become
R2 with a configuration change (blueprint D2) and tests can use `InMemoryArtifactStore`.
"""

from __future__ import annotations

from typing import Any, BinaryIO, Protocol

import aioboto3
from aiobotocore.config import AioConfig
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings
from app.core.errors import NotFoundError, UpstreamError

_S3_ERRORS = (BotoCoreError, ClientError, OSError)


class ArtifactStore(Protocol):
    async def put_file(self, key: str, file: BinaryIO, *, content_type: str) -> None: ...

    async def get_bytes(self, key: str) -> bytes: ...

    async def exists(self, key: str) -> bool: ...

    async def delete(self, key: str) -> None:
        """Remove one object; a missing key is not an error (Stage 6: checkpoint blobs)."""
        ...

    async def list_keys(self, prefix: str) -> list[str]:
        """Every key that starts with `prefix`, sorted (UI round 2: deleting a Study)."""
        ...


def _is_missing(exc: ClientError) -> bool:
    return exc.response.get("Error", {}).get("Code") in {"404", "NoSuchKey", "NoSuchBucket"}


class S3ArtifactStore:
    def __init__(self, settings: Settings) -> None:
        self._session = aioboto3.Session()
        self._bucket = settings.s3_bucket
        self._endpoint_url = settings.s3_endpoint_url
        self._access_key = settings.s3_access_key
        self._secret_key = settings.s3_secret_key.get_secret_value()
        self._region = settings.s3_region
        self._config = AioConfig(
            signature_version="s3v4",
            s3={"addressing_style": "path"},  # local servers have no per-bucket hostnames
            connect_timeout=5,
            read_timeout=60,
            retries={"max_attempts": 2},
        )

    def _client(self) -> Any:  # aioboto3 has no usable type for this per-service client
        return self._session.client(
            "s3",
            endpoint_url=self._endpoint_url,
            aws_access_key_id=self._access_key,
            aws_secret_access_key=self._secret_key,
            region_name=self._region,
            config=self._config,
        )

    async def ensure_bucket(self) -> None:
        """Create the bucket if it does not exist. Safe to repeat."""
        try:
            async with self._client() as s3:
                try:
                    await s3.head_bucket(Bucket=self._bucket)
                except ClientError as exc:
                    if not _is_missing(exc):
                        raise
                    await s3.create_bucket(Bucket=self._bucket)
        except _S3_ERRORS as exc:
            raise UpstreamError("artifact store unavailable") from exc

    async def put_file(self, key: str, file: BinaryIO, *, content_type: str) -> None:
        try:
            async with self._client() as s3:
                await s3.upload_fileobj(
                    file, self._bucket, key, ExtraArgs={"ContentType": content_type}
                )
        except _S3_ERRORS as exc:
            raise UpstreamError("artifact store unavailable") from exc

    async def get_bytes(self, key: str) -> bytes:
        try:
            async with self._client() as s3:
                response = await s3.get_object(Bucket=self._bucket, Key=key)
                async with response["Body"] as body:
                    data: bytes = await body.read()
                    return data
        except ClientError as exc:
            if _is_missing(exc):
                raise NotFoundError("artifact not found") from exc
            raise UpstreamError("artifact store unavailable") from exc
        except _S3_ERRORS as exc:
            raise UpstreamError("artifact store unavailable") from exc

    async def exists(self, key: str) -> bool:
        try:
            async with self._client() as s3:
                try:
                    await s3.head_object(Bucket=self._bucket, Key=key)
                except ClientError as exc:
                    if _is_missing(exc):
                        return False
                    raise
                return True
        except _S3_ERRORS as exc:
            raise UpstreamError("artifact store unavailable") from exc

    async def delete(self, key: str) -> None:
        try:
            async with self._client() as s3:
                await s3.delete_object(Bucket=self._bucket, Key=key)
        except _S3_ERRORS as exc:
            raise UpstreamError("artifact store unavailable") from exc

    async def list_keys(self, prefix: str) -> list[str]:
        keys: list[str] = []
        try:
            async with self._client() as s3:
                paginator = s3.get_paginator("list_objects_v2")
                async for page in paginator.paginate(Bucket=self._bucket, Prefix=prefix):
                    keys.extend(item["Key"] for item in page.get("Contents", []))
        except _S3_ERRORS as exc:
            raise UpstreamError("artifact store unavailable") from exc
        return sorted(keys)

    async def list_objects(self) -> list[tuple[str, int, str]]:
        """(key, size, ETag) of every object, sorted by key: for backups and the restore drill."""
        rows: list[tuple[str, int, str]] = []
        try:
            async with self._client() as s3:
                paginator = s3.get_paginator("list_objects_v2")
                async for page in paginator.paginate(Bucket=self._bucket):
                    for item in page.get("Contents", []):
                        rows.append((item["Key"], int(item["Size"]), str(item["ETag"]).strip('"')))
        except _S3_ERRORS as exc:
            raise UpstreamError("artifact store unavailable") from exc
        return sorted(rows)


class InMemoryArtifactStore:
    """For tests. `put_count` shows whether de-duplication skipped a write."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.put_count = 0

    async def put_file(self, key: str, file: BinaryIO, *, content_type: str) -> None:
        self.objects[key] = file.read()
        self.put_count += 1

    async def get_bytes(self, key: str) -> bytes:
        if key not in self.objects:
            raise NotFoundError("artifact not found")
        return self.objects[key]

    async def exists(self, key: str) -> bool:
        return key in self.objects

    async def delete(self, key: str) -> None:
        self.objects.pop(key, None)

    async def list_keys(self, prefix: str) -> list[str]:
        return sorted(key for key in self.objects if key.startswith(prefix))
