"""Platform adapter exports."""

from app.adapters.base import PlatformAdapter, PublishResult
from app.adapters.facebook_adapter import FacebookAdapter
from app.adapters.instagram_adapter import InstagramAdapter
from app.adapters.telegram_adapter import TelegramAdapter
from app.adapters.whatsapp_adapter import WhatsAppAdapter

__all__ = [
    "PlatformAdapter",
    "PublishResult",
    "TelegramAdapter",
    "InstagramAdapter",
    "FacebookAdapter",
    "WhatsAppAdapter",
]
