"""Object storage. Local filesystem now, S3/MinIO in production.

Callers only ever see opaque `storage_key` strings, so swapping the backend is
an env var. Keys are namespaced `{org}/{document}/{kind}/{name}` which gives
S3 a natural prefix for lifecycle rules and per-tenant deletion.
"""
from __future__ import annotations

import shutil
from abc import ABC, abstractmethod
from pathlib import Path

from ..config import get_settings

settings = get_settings()


class StorageBackend(ABC):
    @abstractmethod
    def put(self, key: str, data: bytes) -> str: ...

    @abstractmethod
    def get(self, key: str) -> bytes: ...

    @abstractmethod
    def exists(self, key: str) -> bool: ...

    @abstractmethod
    def delete_prefix(self, prefix: str) -> int: ...

    @abstractmethod
    def local_path(self, key: str) -> Path | None:
        """Filesystem path if the backend has one, else None.

        Lets PyMuPDF open a PDF by path (zero-copy) on local, while S3 callers
        fall back to `get()` bytes.
        """


class LocalStorage(StorageBackend):
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _p(self, key: str) -> Path:
        # Refuse traversal out of the storage root.
        p = (self.root / key).resolve()
        if not p.is_relative_to(self.root.resolve()):   # L6: path-aware, not a string prefix
            raise ValueError(f"storage key escapes root: {key}")
        return p

    def put(self, key: str, data: bytes) -> str:
        p = self._p(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return key

    def get(self, key: str) -> bytes:
        return self._p(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._p(key).exists()

    def delete_prefix(self, prefix: str) -> int:
        p = self._p(prefix)
        if not p.exists():
            return 0
        n = sum(1 for _ in p.rglob("*") if _.is_file())
        shutil.rmtree(p, ignore_errors=True)
        return n

    def local_path(self, key: str) -> Path | None:
        return self._p(key)


class S3Storage(StorageBackend):  # pragma: no cover - requires boto3 + a bucket
    def __init__(self, bucket: str, endpoint_url: str | None, region: str):
        import boto3

        self.bucket = bucket
        self.client = boto3.client("s3", endpoint_url=endpoint_url, region_name=region)

    def put(self, key: str, data: bytes) -> str:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data)
        return key

    def get(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError:
            return False

    def delete_prefix(self, prefix: str) -> int:
        paginator = self.client.get_paginator("list_objects_v2")
        n = 0
        for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
            objs = [{"Key": o["Key"]} for o in page.get("Contents", [])]
            if objs:
                self.client.delete_objects(Bucket=self.bucket, Delete={"Objects": objs})
                n += len(objs)
        return n

    def local_path(self, key: str) -> Path | None:
        return None


_backend: StorageBackend | None = None


def storage() -> StorageBackend:
    global _backend
    if _backend is None:
        if settings.storage_backend == "s3":
            _backend = S3Storage(settings.s3_bucket, settings.s3_endpoint_url, settings.aws_region)
        else:
            _backend = LocalStorage(settings.storage_root)
    return _backend


def doc_key(org_id, document_id, kind: str, name: str) -> str:
    return f"{org_id}/{document_id}/{kind}/{name}"
