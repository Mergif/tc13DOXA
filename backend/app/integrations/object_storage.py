"""Where candidate files are stored: the Neon Object Storage bucket (S3-compatible) or,
for tests and offline work, a local folder. Only the key is stored in Postgres
(``candidate_documents.storage_key``); the bytes live here.

The bucket is private: files are never exposed by URL. The API checks permissions,
then streams the file (see services/applications.py)."""

from collections.abc import Iterator
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import settings
from app.services.errors import ServiceError


class StorageError(ServiceError):
    """The storage service failed: returned to the client as 503, nothing is saved."""

    status_code = 503


@lru_cache
def _s3():
    return boto3.client(
        "s3",
        endpoint_url=settings.AWS_ENDPOINT_URL_S3,
        region_name=settings.AWS_REGION,
        aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
        aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
        # Neon requires path-style addressing and SigV4.
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                      retries={"max_attempts": 3, "mode": "standard"}, connect_timeout=10, read_timeout=60),
    )


def _local_path(key: str):
    root = settings.UPLOAD_DIR.resolve()
    path = (root / key).resolve()
    if root not in path.parents:
        raise StorageError("Invalid storage key")  # never built from user input
    return path


def put(key: str, content: bytes, content_type: str) -> None:
    if settings.storage_backend == "s3":
        try:
            _s3().put_object(Bucket=settings.S3_BUCKET, Key=key, Body=content, ContentType=content_type)
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(f"Upload to object storage failed: {type(exc).__name__}") from None
        return
    path = _local_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def delete(key: str) -> None:
    """Best effort: used to clean up a file whose database row could not be saved."""
    try:
        if settings.storage_backend == "s3":
            _s3().delete_object(Bucket=settings.S3_BUCKET, Key=key)
        else:
            _local_path(key).unlink(missing_ok=True)
    except (BotoCoreError, ClientError, OSError, StorageError):
        pass


def open_stream(key: str) -> Iterator[bytes] | None:
    """The file's bytes in chunks, or None when the file does not exist."""
    if settings.storage_backend == "s3":
        try:
            body = _s3().get_object(Bucket=settings.S3_BUCKET, Key=key)["Body"]
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404", "NotFound"):
                return None
            raise StorageError(f"Download from object storage failed: {type(exc).__name__}") from None
        except BotoCoreError as exc:
            raise StorageError(f"Download from object storage failed: {type(exc).__name__}") from None
        return body.iter_chunks(chunk_size=64 * 1024)
    path = _local_path(key)
    if not path.is_file():
        return None

    def chunks():
        with path.open("rb") as f:
            while chunk := f.read(64 * 1024):
                yield chunk
    return chunks()
