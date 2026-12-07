"""Application configuration loaded from environment and local .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "marketing_bot.db"

load_dotenv(BASE_DIR / ".env")


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class AppConfig:
    app_host: str = os.getenv("APP_HOST", "127.0.0.1")
    app_port: int = int(os.getenv("APP_PORT", "8000"))
    dry_run: bool = _as_bool(os.getenv("DRY_RUN"), default=True)
    timezone: str = os.getenv("TIMEZONE", "Africa/Lagos")
    public_base_url: str = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")

    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_admin_ids: str = os.getenv("TELEGRAM_ADMIN_IDS", "")

    meta_access_token: str = os.getenv("META_ACCESS_TOKEN", "")
    instagram_business_account_id: str = os.getenv("INSTAGRAM_BUSINESS_ACCOUNT_ID", "")
    facebook_page_id: str = os.getenv("FACEBOOK_PAGE_ID", "")
    meta_graph_api_version: str = os.getenv("META_GRAPH_API_VERSION", "v21.0")

    whatsapp_access_token: str = os.getenv("WHATSAPP_ACCESS_TOKEN", "")
    whatsapp_phone_number_id: str = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
    whatsapp_default_template: str = os.getenv("WHATSAPP_DEFAULT_TEMPLATE", "")


def ensure_directories() -> None:
    """Create data and upload directories if they do not exist."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


settings = AppConfig()
ensure_directories()
