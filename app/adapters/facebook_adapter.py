"""Facebook Page Graph API adapter supporting single-photo, multi-photo, and text posts."""

from __future__ import annotations

import uuid
from typing import Any

import httpx

from app.adapters.base import (
    PlatformAdapter,
    PublishResult,
    build_public_media_urls,
    resolve_local_media_files,
)


class FacebookAdapter(PlatformAdapter):
    platform_name = "facebook"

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
        public_urls = build_public_media_urls(media_paths, preferences.get("public_base_url", ""))

        if dry_run:
            return PublishResult(
                platform=self.platform_name,
                target_name=target_name,
                target_identifier=target_identifier,
                success=True,
                mode="dry_run",
                external_post_id=f"dry-fb-{uuid.uuid4().hex[:8]}",
                details={
                    "media_count": len(local_files) or len(public_urls),
                    "method": "multi_photo_feed" if len(local_files) > 1 else ("photos" if local_files else "feed"),
                },
            )

        access_token = (config.get("access_token") or "").strip()
        page_id = (target_identifier or config.get("page_id") or "").strip()
        version = (config.get("graph_api_version") or "v21.0").strip()

        if not access_token or not page_id:
            return PublishResult(
                platform=self.platform_name,
                target_name=target_name,
                target_identifier=target_identifier,
                success=False,
                mode="live",
                error_message="Missing Facebook Page Access Token or Page ID.",
            )

        base_url = f"https://graph.facebook.com/{version}/{page_id}"
        try:
            async with httpx.AsyncClient(timeout=45.0) as client:
                if len(local_files) == 1:
                    path = local_files[0]
                    resp = await client.post(
                        f"{base_url}/photos",
                        data={"caption": caption, "access_token": access_token},
                        files={"source": (path.name, path.read_bytes(), "image/jpeg")},
                    )
                    data = resp.json()
                    post_id = data.get("post_id") or data.get("id")
                    if not post_id:
                        return PublishResult(
                            platform=self.platform_name,
                            target_name=target_name,
                            target_identifier=page_id,
                            success=False,
                            mode="live",
                            error_message=str(data.get("error", data)),
                        )
                    return PublishResult(
                        platform=self.platform_name,
                        target_name=target_name,
                        target_identifier=page_id,
                        success=True,
                        mode="live",
                        external_post_id=str(post_id),
                    )

                if len(local_files) > 1:
                    # Upload each photo unpublished, then attach all to a single feed post
                    attached_media: list[dict[str, str]] = []
                    for path in local_files[:10]:
                        up_resp = await client.post(
                            f"{base_url}/photos",
                            data={"published": "false", "access_token": access_token},
                            files={"source": (path.name, path.read_bytes(), "image/jpeg")},
                        )
                        up_data = up_resp.json()
                        if not up_data.get("id"):
                            return PublishResult(
                                platform=self.platform_name,
                                target_name=target_name,
                                target_identifier=page_id,
                                success=False,
                                mode="live",
                                error_message=str(up_data.get("error", up_data)),
                            )
                        attached_media.append({"media_fbid": up_data["id"]})

                    feed_payload: dict[str, Any] = {
                        "message": caption,
                        "access_token": access_token,
                    }
                    for idx, item in enumerate(attached_media):
                        feed_payload[f"attached_media[{idx}]"] = f'{{"media_fbid":"{item["media_fbid"]}"}}'

                    feed_resp = await client.post(f"{base_url}/feed", data=feed_payload)
                    feed_data = feed_resp.json()
                    if not feed_data.get("id"):
                        return PublishResult(
                            platform=self.platform_name,
                            target_name=target_name,
                            target_identifier=page_id,
                            success=False,
                            mode="live",
                            error_message=str(feed_data.get("error", feed_data)),
                        )
                    return PublishResult(
                        platform=self.platform_name,
                        target_name=target_name,
                        target_identifier=page_id,
                        success=True,
                        mode="live",
                        external_post_id=str(feed_data["id"]),
                    )

                # Text-only feed post fallback
                resp = await client.post(
                    f"{base_url}/feed",
                    data={"message": caption, "access_token": access_token},
                )
                data = resp.json()
                if not data.get("id"):
                    return PublishResult(
                        platform=self.platform_name,
                        target_name=target_name,
                        target_identifier=page_id,
                        success=False,
                        mode="live",
                        error_message=str(data.get("error", data)),
                    )
                return PublishResult(
                    platform=self.platform_name,
                    target_name=target_name,
                    target_identifier=page_id,
                    success=True,
                    mode="live",
                    external_post_id=str(data["id"]),
                )
        except Exception as exc:
            return PublishResult(
                platform=self.platform_name,
                target_name=target_name,
                target_identifier=page_id,
                success=False,
                mode="live",
                error_message=str(exc),
            )
