from __future__ import annotations

from pathlib import Path

from .storage import STATIC_DIR


STATIC_MEDIA_PREFIX = "/api/irtyshdev/media/"


def plan_asset_filename(property_type: str, rooms: int | None) -> str:
    if property_type == "house":
        return "plan-cottage.png"
    if property_type == "land":
        return "plan-land.png"
    if rooms is not None and rooms <= 0:
        return "plan-studio.png"
    if rooms == 1:
        return "plan-1k.png"
    if rooms == 2:
        return "plan-2k.png"
    return "plan-3k.png"


def plan_asset_url(property_type: str, rooms: int | None) -> str:
    return f"{STATIC_MEDIA_PREFIX}images/{plan_asset_filename(property_type, rooms)}"


def static_media_file(url: str | None) -> Path | None:
    if not url or not url.startswith(STATIC_MEDIA_PREFIX):
        return None
    relative_path = url.removeprefix(STATIC_MEDIA_PREFIX)
    root = STATIC_DIR.resolve()
    candidate = (root / relative_path).resolve()
    if root not in candidate.parents or not candidate.is_file():
        return None
    return candidate
