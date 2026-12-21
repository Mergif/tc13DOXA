"""Object storage: the S3 path (Neon bucket) with botocore's Stubber, no network;
the local path; and cleanup when the database row cannot be saved."""

import io

import pytest
from botocore.stub import Stubber
from fastapi import UploadFile

from app.core.config import settings
from app.integrations import object_storage
from app.integrations.object_storage import StorageError
from app.models.enums import DocumentType


@pytest.fixture()
def s3(monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "s3")
    monkeypatch.setattr(settings, "AWS_ENDPOINT_URL_S3", "https://storage.example.test")
    monkeypatch.setattr(settings, "AWS_REGION", "us-east-2")
    monkeypatch.setattr(settings, "AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setattr(settings, "AWS_SECRET_ACCESS_KEY", "test")
    object_storage._s3.cache_clear()
    client = object_storage._s3()
    with Stubber(client) as stub:
        yield stub
    object_storage._s3.cache_clear()


def test_put_sends_bucket_key_and_type(s3):
    s3.add_response("put_object", {}, {"Bucket": "uploads", "Key": "candidates/a/cv.pdf",
                                       "Body": b"%PDF-x", "ContentType": "application/pdf"})
    object_storage.put("candidates/a/cv.pdf", b"%PDF-x", "application/pdf")
    s3.assert_no_pending_responses()


def test_client_uses_path_style_and_sigv4(s3):
    config = object_storage._s3().meta.config
    assert config.s3["addressing_style"] == "path" and config.signature_version == "s3v4"


def test_missing_object_is_none(s3):
    s3.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404)
    assert object_storage.open_stream("candidates/a/missing.pdf") is None


def test_storage_failure_is_a_503(s3):
    s3.add_client_error("put_object", service_error_code="AccessDenied", http_status_code=403)
    with pytest.raises(StorageError) as exc:
        object_storage.put("k", b"x", "application/pdf")
    assert exc.value.status_code == 503 and "test" not in exc.value.detail  # no credential in the message


def test_local_round_trip_and_no_path_escape(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    object_storage.put("candidates/a/cv.pdf", b"%PDF-1", "application/pdf")
    assert b"".join(object_storage.open_stream("candidates/a/cv.pdf")) == b"%PDF-1"
    assert object_storage.open_stream("candidates/a/none.pdf") is None
    with pytest.raises(StorageError):
        object_storage.put("../../outside.pdf", b"x", "application/pdf")


def test_file_removed_when_row_cannot_be_saved(session, make, tmp_path, monkeypatch):
    from app.services.applications import store_upload

    monkeypatch.setattr(settings, "STORAGE_BACKEND", "local")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    candidate = make.candidate()
    upload = UploadFile(io.BytesIO(b"%PDF-1.4"), filename="cv.pdf")

    def fail():
        raise RuntimeError("database down")
    monkeypatch.setattr(session, "commit", fail)
    with pytest.raises(RuntimeError):
        store_upload(session, candidate, upload, DocumentType.CV)
    assert list(tmp_path.rglob("*.pdf")) == []
