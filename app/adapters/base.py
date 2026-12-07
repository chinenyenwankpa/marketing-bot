"""Base interface and result types for social platform publishing adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import UPLOAD_DIR


@dataclass
class PublishResult:
    platform: str
    target_name: str
    target_identifier: str
    success: bool
    mode: str  # "live" | "dry_run"
    external_post_id: str | None = None
    error_message: str | None = None
    details: dict[str, Any] | None = None


def resolve_local_media_files(media_paths: list[str]) -> list[Path]:
    """Resolve stored relative/URL media paths (e.g. '/uploads/bag.jpg') to local disk Paths."""
    resolved: list[Path] = []
    for raw in media_paths:
        if not raw:
            continue
        cleaned = raw.strip()
        if cleaned.startswith("/uploads/"):
            candidate = UPLOAD_DIR / cleaned[len("/uploads/") :]
        else:
            candidate = Path(cleaned)
            if not candidate.is_absolute():
                candidate = UPLOAD_DIR / candidate
        if candidate.exists() and candidate.is_file():
            resolved.append(candidate)
    return resolved


def build_public_media_urls(media_paths: list[str], public_base_url: str) -> list[str]:
    """Convert stored media paths to public HTTPS URLs required by Meta Graph APIs."""
    base = (public_base_url or "").strip().rstrip("/")
    urls: list[str] = []
    for raw in media_paths:
        cleaned = (raw or "").strip()
        if not cleaned:
            continue
        if cleaned.startswith(("http://", "https://")):
            urls.append(cleaned)
        elif base:
            if not cleaned.startswith("/"):
                cleaned = f"/uploads/{cleaned}"
            urls.append(f"{base}{cleaned}")
    return urls


class PlatformAdapter(ABC):
    """Abstract base class for all marketing platform adapters."""

    platform_name: str

    @abstractmethod
    async def publish(
        self,
        *,
        target_name: str,
        target_identifier: str,
        caption: str,
        media_paths: list[str],
        config: dict[str, Any],
        dry_run: bool,
        preferences: dict[str, str],
    ) -> PublishResult:
        """Publish a product post (caption + images) to the given target."""
        raise NotImplementedError
