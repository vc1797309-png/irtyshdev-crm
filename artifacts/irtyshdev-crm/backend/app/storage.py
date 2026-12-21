from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import boto3
from botocore.client import BaseClient

from .models import Asset

BACKEND_DIR = Path(__file__).resolve().parents[1]
UPLOAD_DIR = Path(os.environ.get("CRM_UPLOAD_DIR", str(BACKEND_DIR / "uploads"))).resolve()
STATIC_DIR = BACKEND_DIR / "static"
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}
S3_KEYS = ("YC_S3_BUCKET", "YC_S3_ACCESS_KEY", "YC_S3_SECRET_KEY")


def safe_filename(filename: str | None) -> str:
    raw = Path(filename or "image").name
    clean = re.sub(r"[^A-Za-z0-9._-]+", "-", raw).strip(".-")
    return (clean or "image")[:180]


def detect_image_mime(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def get_s3_client() -> tuple[BaseClient | None, str | None]:
    present = [bool(os.environ.get(key)) for key in S3_KEYS]
    if any(present) and not all(present):
        raise RuntimeError("YC_S3_BUCKET, YC_S3_ACCESS_KEY and YC_S3_SECRET_KEY must be set together.")
    if not all(present):
        return None, None
    endpoint = os.environ.get("YC_S3_ENDPOINT", "https://storage.yandexcloud.net")
    client = boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=os.environ.get("YC_S3_REGION", "ru-central1"),
        aws_access_key_id=os.environ["YC_S3_ACCESS_KEY"],
        aws_secret_access_key=os.environ["YC_S3_SECRET_KEY"],
    )
    return client, os.environ["YC_S3_BUCKET"]


def store_asset(asset_id: str, filename: str, mime_type: str, data: bytes) -> tuple[str, str, str]:
    client, bucket = get_s3_client()
    if client and bucket:
        key = f"irtyshdev-crm/{asset_id}/{safe_filename(filename)}"
        client.put_object(Bucket=bucket, Key=key, Body=data, ContentType=mime_type)
        return f"/api/irtyshdev/uploads/{asset_id}", "s3", key

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    path = UPLOAD_DIR / f"{asset_id}-{safe_filename(filename)}"
    path.write_bytes(data)
    return f"/api/irtyshdev/uploads/{asset_id}", "local", path.name


def read_asset(asset: Asset) -> tuple[bytes, str]:
    if asset.storage_type == "s3":
        client, bucket = get_s3_client()
        if not client or not bucket:
            raise RuntimeError("Yandex S3 credentials are required to read this asset.")
        response: dict[str, Any] = client.get_object(Bucket=bucket, Key=asset.storage_key)
        return response["Body"].read(), asset.mime_type

    path = (UPLOAD_DIR / asset.storage_key).resolve()
    if UPLOAD_DIR not in path.parents:
        raise ValueError("Invalid stored asset path.")
    return path.read_bytes(), asset.mime_type
