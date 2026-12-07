"""Instagram Graph API adapter: single & carousel publishing plus follower peak-time insights."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

import httpx

from app.adapters.base import (
    PlatformAdapter,
    PublishResult,
    build_public_media_urls,
    resolve_local_media_files,
)

# Realistic default engagement curve used when running in dry-run / before Meta credentials are linked
DEFAULT_SIMULATED_HOURLY_ACTIVITY: dict[int, int] = {
    0: 42, 1: 25, 2: 15, 3: 11, 4: 12, 5: 19,
    6: 48, 7: 89, 8: 142, 9: 175, 10: 198, 11: 215,
    12: 248, 13: 236, 14: 204, 15: 195, 16: 221, 17: 268,
    18: 332, 19: 389, 20: 412, 21: 365, 22: 254, 23: 118,
}


class InstagramAdapter(PlatformAdapter):
    platform_name = "instagram"

    async def fetch_peak_activity(
        self,
        config: dict[str, Any],
        dry_run: bool,
    ) -> dict[str, Any]:
        """
        Query Instagram Insights (`online_followers`) to find the hours when followers are most active.
        Falls back to simulated hourly distribution when in dry-run or missing credentials.
        """
        access_token = (config.get("access_token") or "").strip()
        ig_user_id = (config.get("ig_business_account_id") or "").strip()
        version = (config.get("graph_api_version") or "v21.0").strip()

        if not dry_run and access_token and ig_user_id:
            url = f"https://graph.facebook.com/{version}/{ig_user_id}/insights"
            params = {
                "metric": "online_followers",
                "period": "lifetime",
                "access_token": access_token,
            }
            try:
                async with httpx.AsyncClient(timeout=25.0) as client:
                    resp = await client.get(url, params=params)
                    payload = resp.json()
                    if "data" in payload and payload["data"]:
                        values = payload["data"][0].get("values", [])
                        if values:
                            # Meta returns { "0": count, "1": count, ... "23": count }
                            raw_hours = values[-1].get("value", {})
                            hourly = [
                                {
                                    "hour_of_day": h,
                                    "label": f"{h:02d}:00",
                                    "active_followers": int(raw_hours.get(str(h), 0)),
                                }
                                for h in range(24)
                            ]
                            return self._summarize_peak_hours(hourly, source="live_api")
            except Exception as exc:
                # Fall through with diagnostic note if API call failed
                simulated = self._build_simulated_hourly()
                summary = self._summarize_peak_hours(simulated, source="simulated")
                summary["warning"] = f"Live IG insights fetch failed ({exc}); showing simulated data."
                return summary

        simulated = self._build_simulated_hourly()
        return self._summarize_peak_hours(simulated, source="simulated")

    @staticmethod
    def _build_simulated_hourly() -> list[dict[str, Any]]:
        return [
            {
                "hour_of_day": h,
                "label": f"{h:02d}:00",
                "active_followers": DEFAULT_SIMULATED_HOURLY_ACTIVITY[h],
            }
            for h in range(24)
        ]

    @staticmethod
    def _summarize_peak_hours(hourly: list[dict[str, Any]], source: str) -> dict[str, Any]:
        ranked = sorted(hourly, key=lambda x: x["active_followers"], reverse=True)
        best = ranked[0] if ranked else {"hour_of_day": 20, "label": "20:00", "active_followers": 0}
        return {
            "source": source,
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "recommended_time": best["label"],
            "recommended_hour": best["hour_of_day"],
            "top_hours": ranked[:5],
            "hourly": hourly,
        }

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
                external_post_id=f"dry-ig-{uuid.uuid4().hex[:8]}",
                details={
                    "post_type": "carousel" if len(media_paths) > 1 else "single_image",
                    "media_count": len(local_files) or len(public_urls),
                },
            )

        access_token = (config.get("access_token") or "").strip()
        ig_user_id = (target_identifier or config.get("ig_business_account_id") or "").strip()
        version = (config.get("graph_api_version") or "v21.0").strip()

        if not access_token or not ig_user_id:
            return PublishResult(
                platform=self.platform_name,
                target_name=target_name,
                target_identifier=target_identifier,
                success=False,
                mode="live",
                error_message="Missing Meta Access Token or Instagram Business Account ID.",
            )

        if not public_urls:
            return PublishResult(
                platform=self.platform_name,
                target_name=target_name,
                target_identifier=target_identifier,
                success=False,
                mode="live",
                error_message=(
                    "Instagram Graph API requires at least 1 publicly reachable HTTPS image URL. "
                    "Set PUBLIC_BASE_URL (e.g. ngrok/tunnel) in Settings so uploaded images are public."
                ),
            )

        base_url = f"https://graph.facebook.com/{version}/{ig_user_id}"
        try:
            async with httpx.AsyncClient(timeout=45.0) as client:
                if len(public_urls) == 1:
                    create_resp = await client.post(
                        f"{base_url}/media",
                        data={
                            "image_url": public_urls[0],
                            "caption": caption[:2200],
                            "access_token": access_token,
                        },
                    )
                    create_data = create_resp.json()
                    creation_id = create_data.get("id")
                    if not creation_id:
                        return PublishResult(
                            platform=self.platform_name,
                            target_name=target_name,
                            target_identifier=ig_user_id,
                            success=False,
                            mode="live",
                            error_message=str(create_data.get("error", create_data)),
                        )
                else:
                    # Carousel container (up to 10 images)
                    child_ids: list[str] = []
                    for img_url in public_urls[:10]:
                        child_resp = await client.post(
                            f"{base_url}/media",
                            data={
                                "image_url": img_url,
                                "is_carousel_item": "true",
                                "access_token": access_token,
                            },
                        )
                        child_data = child_resp.json()
                        if not child_data.get("id"):
                            return PublishResult(
                                platform=self.platform_name,
                                target_name=target_name,
                                target_identifier=ig_user_id,
                                success=False,
                                mode="live",
                                error_message=str(child_data.get("error", child_data)),
                            )
                        child_ids.append(child_data["id"])

                    carousel_resp = await client.post(
                        f"{base_url}/media",
                        data={
                            "media_type": "CAROUSEL",
                            "children": ",".join(child_ids),
                            "caption": caption[:2200],
                            "access_token": access_token,
                        },
                    )
                    carousel_data = carousel_resp.json()
                    creation_id = carousel_data.get("id")
                    if not creation_id:
                        return PublishResult(
                            platform=self.platform_name,
                            target_name=target_name,
                            target_identifier=ig_user_id,
                            success=False,
                            mode="live",
                            error_message=str(carousel_data.get("error", carousel_data)),
                        )

                pub_resp = await client.post(
                    f"{base_url}/media_publish",
                    data={"creation_id": creation_id, "access_token": access_token},
                )
                pub_data = pub_resp.json()
                if not pub_data.get("id"):
                    return PublishResult(
                        platform=self.platform_name,
                        target_name=target_name,
                        target_identifier=ig_user_id,
                        success=False,
                        mode="live",
                        error_message=str(pub_data.get("error", pub_data)),
                    )
                return PublishResult(
                    platform=self.platform_name,
                    target_name=target_name,
                    target_identifier=ig_user_id,
                    success=True,
                    mode="live",
                    external_post_id=str(pub_data["id"]),
                )
        except Exception as exc:
            return PublishResult(
                platform=self.platform_name,
                target_name=target_name,
                target_identifier=ig_user_id,
                success=False,
                mode="live",
                error_message=str(exc),
            )
