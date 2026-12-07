"""WhatsApp Cloud API adapter supporting local media upload + multi-image broadcast."""

from __future__ import annotations

import mimetypes
import uuid
from typing import Any

import httpx

from app.adapters.base import PlatformAdapter, PublishResult, resolve_local_media_files


class WhatsAppAdapter(PlatformAdapter):
    platform_name = "whatsapp"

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
        recipient = (target_identifier or "").strip().lstrip("+")

        if dry_run:
            return PublishResult(
                platform=self.platform_name,
                target_name=target_name,
                target_identifier=target_identifier,
                success=True,
                mode="dry_run",
                external_post_id=f"dry-wa-{uuid.uuid4().hex[:8]}",
                details={
                    "media_files_attached": len(local_files),
                    "recipient": target_identifier,
                },
            )

        access_token = (config.get("access_token") or "").strip()
        phone_number_id = (config.get("phone_number_id") or "").strip()
        version = (config.get("graph_api_version") or "v21.0").strip()

        if not access_token or not phone_number_id:
            return PublishResult(
                platform=self.platform_name,
                target_name=target_name,
                target_identifier=target_identifier,
                success=False,
                mode="live",
                error_message="Missing WhatsApp Cloud API Access Token or Phone Number ID.",
            )

        if not recipient:
            return PublishResult(
                platform=self.platform_name,
                target_name=target_name,
                target_identifier=target_identifier,
                success=False,
                mode="live",
                error_message="Missing WhatsApp recipient phone number (international format without +).",
            )

        headers = {"Authorization": f"Bearer {access_token}"}
        base_url = f"https://graph.facebook.com/{version}/{phone_number_id}"

        try:
            async with httpx.AsyncClient(timeout=45.0, headers=headers) as client:
                if local_files:
                    message_ids: list[str] = []
                    for idx, path in enumerate(local_files[:10]):
                        mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
                        up_resp = await client.post(
                            f"{base_url}/media",
                            data={"messaging_product": "whatsapp"},
                            files={"file": (path.name, path.read_bytes(), mime)},
                        )
                        up_data = up_resp.json()
                        media_id = up_data.get("id")
                        if not media_id:
                            return PublishResult(
                                platform=self.platform_name,
                                target_name=target_name,
                                target_identifier=target_identifier,
                                success=False,
                                mode="live",
                                error_message=str(up_data.get("error", up_data)),
                            )

                        image_obj: dict[str, Any] = {"id": media_id}
                        if idx == 0:
                            image_obj["caption"] = caption[:1024]

                        msg_resp = await client.post(
                            f"{base_url}/messages",
                            json={
                                "messaging_product": "whatsapp",
                                "to": recipient,
                                "type": "image",
                                "image": image_obj,
                            },
                        )
                        msg_data = msg_resp.json()
                        msgs = msg_data.get("messages", [])
                        if not msgs:
                            return PublishResult(
                                platform=self.platform_name,
                                target_name=target_name,
                                target_identifier=target_identifier,
                                success=False,
                                mode="live",
                                error_message=str(msg_data.get("error", msg_data)),
                            )
                        message_ids.append(msgs[0]["id"])

                    return PublishResult(
                        platform=self.platform_name,
                        target_name=target_name,
                        target_identifier=target_identifier,
                        success=True,
                        mode="live",
                        external_post_id=",".join(message_ids),
                    )

                msg_resp = await client.post(
                    f"{base_url}/messages",
                    json={
                        "messaging_product": "whatsapp",
                        "to": recipient,
                        "type": "text",
                        "text": {"body": caption[:4096]},
                    },
                )
                msg_data = msg_resp.json()
                msgs = msg_data.get("messages", [])
                if not msgs:
                    return PublishResult(
                        platform=self.platform_name,
                        target_name=target_name,
                        target_identifier=target_identifier,
                        success=False,
                        mode="live",
                        error_message=str(msg_data.get("error", msg_data)),
                    )
                return PublishResult(
                    platform=self.platform_name,
                    target_name=target_name,
                    target_identifier=target_identifier,
                    success=True,
                    mode="live",
                    external_post_id=msgs[0]["id"],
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
