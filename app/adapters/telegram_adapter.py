"""Telegram Bot API adapter supporting multi-photo albums, single photos, and group discovery."""

from __future__ import annotations

import json
import uuid
from typing import Any

import httpx

from app.adapters.base import PlatformAdapter, PublishResult, resolve_local_media_files


class TelegramAdapter(PlatformAdapter):
    platform_name = "telegram"

    @staticmethod
    def _base_url(bot_token: str) -> str:
        return f"https://api.telegram.org/bot{bot_token.strip()}"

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
        local_files = resolve_local_media_files(media_paths)
        bot_token = (config.get("bot_token") or "").strip()

        if dry_run:
            return PublishResult(
                platform=self.platform_name,
                target_name=target_name,
                target_identifier=target_identifier,
                success=True,
                mode="dry_run",
                external_post_id=f"dry-tg-{uuid.uuid4().hex[:8]}",
                details={
                    "media_files_attached": len(local_files),
                    "method": "sendMediaGroup" if len(local_files) > 1 else ("sendPhoto" if local_files else "sendMessage"),
                },
            )

        if not bot_token:
            return PublishResult(
                platform=self.platform_name,
                target_name=target_name,
                target_identifier=target_identifier,
                success=False,
                mode="live",
                error_message="Missing Telegram Bot Token. Add it in Platform Settings or .env.",
            )

        base = self._base_url(bot_token)
        try:
            async with httpx.AsyncClient(timeout=45.0) as client:
                if len(local_files) > 1:
                    # Telegram allows up to 10 media items per media group
                    batch = local_files[:10]
                    media_payload = []
                    files_dict: dict[str, Any] = {}
                    for idx, path in enumerate(batch):
                        attach_key = f"photo_{idx}"
                        item: dict[str, Any] = {
                            "type": "photo",
                            "media": f"attach://{attach_key}",
                        }
                        if idx == 0:
                            item["caption"] = caption[:1024]
                            item["parse_mode"] = "HTML"
                        media_payload.append(item)
                        files_dict[attach_key] = (path.name, path.read_bytes(), "image/jpeg")

                    resp = await client.post(
                        f"{base}/sendMediaGroup",
                        data={"chat_id": target_identifier, "media": json.dumps(media_payload)},
                        files=files_dict,
                    )
                    data = resp.json()
                    if not data.get("ok"):
                        return PublishResult(
                            platform=self.platform_name,
                            target_name=target_name,
                            target_identifier=target_identifier,
                            success=False,
                            mode="live",
                            error_message=data.get("description", "Telegram sendMediaGroup failed"),
                        )
                    msg_ids = [str(m.get("message_id")) for m in data.get("result", [])]
                    return PublishResult(
                        platform=self.platform_name,
                        target_name=target_name,
                        target_identifier=target_identifier,
                        success=True,
                        mode="live",
                        external_post_id=",".join(msg_ids),
                    )

                if len(local_files) == 1:
                    path = local_files[0]
                    resp = await client.post(
                        f"{base}/sendPhoto",
                        data={
                            "chat_id": target_identifier,
                            "caption": caption[:1024],
                            "parse_mode": "HTML",
                        },
                        files={"photo": (path.name, path.read_bytes(), "image/jpeg")},
                    )
                    data = resp.json()
                    if not data.get("ok"):
                        return PublishResult(
                            platform=self.platform_name,
                            target_name=target_name,
                            target_identifier=target_identifier,
                            success=False,
                            mode="live",
                            error_message=data.get("description", "Telegram sendPhoto failed"),
                        )
                    return PublishResult(
                        platform=self.platform_name,
                        target_name=target_name,
                        target_identifier=target_identifier,
                        success=True,
                        mode="live",
                        external_post_id=str(data["result"]["message_id"]),
                    )

                resp = await client.post(
                    f"{base}/sendMessage",
                    json={
                        "chat_id": target_identifier,
                        "text": caption[:4096],
                        "parse_mode": "HTML",
                    },
                )
                data = resp.json()
                if not data.get("ok"):
                    return PublishResult(
                        platform=self.platform_name,
                        target_name=target_name,
                        target_identifier=target_identifier,
                        success=False,
                        mode="live",
                        error_message=data.get("description", "Telegram sendMessage failed"),
                    )
                return PublishResult(
                    platform=self.platform_name,
                    target_name=target_name,
                    target_identifier=target_identifier,
                    success=True,
                    mode="live",
                    external_post_id=str(data["result"]["message_id"]),
                )
        except Exception as exc:
            return PublishResult(
                platform=self.platform_name,
                target_name=target_name,
                target_identifier=target_identifier,
                success=False,
                mode="live",
                error_message=str(exc),
            )

    async def discover_chats(self, bot_token: str) -> list[dict[str, Any]]:
        """Query recent getUpdates to list Telegram groups/channels where the bot saw activity."""
        token = (bot_token or "").strip()
        if not token:
            return []
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.get(f"{self._base_url(token)}/getUpdates")
            data = resp.json()
            if not data.get("ok"):
                return []
            seen: dict[str, dict[str, Any]] = {}
            for update in data.get("result", []):
                for key in ("message", "channel_post", "my_chat_member"):
                    obj = update.get(key)
                    if obj and isinstance(obj, dict) and "chat" in obj:
                        chat = obj["chat"]
                        cid = str(chat["id"])
                        seen[cid] = {
                            "chat_id": cid,
                            "title": chat.get("title") or chat.get("username") or chat.get("first_name") or cid,
                            "type": chat.get("type", "group"),
                        }
            return list(seen.values())
