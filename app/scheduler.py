"""Campaign execution engine, Instagram peak-time resolver, and APScheduler runner."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.adapters import (
    FacebookAdapter,
    InstagramAdapter,
    PlatformAdapter,
    TelegramAdapter,
    WhatsAppAdapter,
)
from app.caption_builder import build_caption
from app.database import Database

logger = logging.getLogger(__name__)


class MarketingEngine:
    """Coordinates publishing across platforms and manages recurring daily schedules."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self.scheduler = AsyncIOScheduler()
        self.ig_adapter = InstagramAdapter()
        self.tg_adapter = TelegramAdapter()
        self.adapters: dict[str, PlatformAdapter] = {
            "telegram": self.tg_adapter,
            "instagram": self.ig_adapter,
            "facebook": FacebookAdapter(),
            "whatsapp": WhatsAppAdapter(),
        }
        self._started = False

    def start(self) -> None:
        if not self._started:
            self.scheduler.start()
            self._started = True
        self.sync_scheduler_jobs()

    def shutdown(self) -> None:
        if self._started:
            self.scheduler.shutdown(wait=False)
            self._started = False

    async def get_ig_peak_insights(self, refresh: bool = True) -> dict[str, Any]:
        """Return hourly follower activity and recommended optimal IG posting hour."""
        cached = self.db.get_ig_insights()
        if cached and not refresh:
            hourly = [
                {
                    "hour_of_day": r["hour_of_day"],
                    "label": f"{r['hour_of_day']:02d}:00",
                    "active_followers": r["active_followers"],
                }
                for r in cached
            ]
            source = cached[0]["source"]
            summary = self.ig_adapter._summarize_peak_hours(hourly, source=source)
            summary["fetched_at"] = cached[0]["fetched_at"]
            return summary

        ig_setting = self.db.get_platform_setting("instagram") or {"config": {}}
        dry_run = self.db.is_dry_run()
        insights = await self.ig_adapter.fetch_peak_activity(ig_setting["config"], dry_run=dry_run)
        self.db.save_ig_insights(insights["hourly"], insights["source"])
        return insights

    def _resolve_targets_for_run(
        self,
        platforms: list[str],
        target_ids: list[int],
    ) -> list[dict[str, Any]]:
        all_targets = self.db.list_targets()
        by_id = {t["id"]: t for t in all_targets}

        chosen: list[dict[str, Any]] = []
        seen_ids: set[int] = set()

        for tid in target_ids:
            t = by_id.get(tid)
            if t and t["platform"] in platforms and tid not in seen_ids:
                chosen.append(t)
                seen_ids.add(tid)

        # For any selected platform that had no explicit target IDs passed, fall back to default targets
        for plat in platforms:
            if any(t["platform"] == plat for t in chosen):
                continue
            defaults = [t for t in all_targets if t["platform"] == plat and t["selected_by_default"]]
            if defaults:
                chosen.extend(defaults)
                continue
            # Fallback virtual target for single-account platforms (IG / FB) if configured
            setting = self.db.get_platform_setting(plat)
            cfg = setting["config"] if setting else {}
            if plat == "instagram":
                ident = cfg.get("ig_business_account_id") or "default_ig_account"
                chosen.append(
                    {
                        "id": None,
                        "platform": "instagram",
                        "name": "Primary Instagram Account",
                        "target_identifier": ident,
                    }
                )
            elif plat == "facebook":
                ident = cfg.get("page_id") or "default_fb_page"
                chosen.append(
                    {
                        "id": None,
                        "platform": "facebook",
                        "name": "Primary Facebook Page",
                        "target_identifier": ident,
                    }
                )
        return chosen

    async def execute_campaign(
        self,
        *,
        product_id: int,
        platforms: list[str],
        target_ids: list[int] | None = None,
        schedule_id: int | None = None,
        custom_caption_override: str = "",
    ) -> dict[str, Any]:
        """Publish a product across all selected platforms and targets, logging every delivery."""
        product = self.db.get_product(product_id)
        if not product:
            raise ValueError(f"Product {product_id} not found")

        preferences = self.db.get_preferences()
        dry_run = self.db.is_dry_run()
        resolved_targets = self._resolve_targets_for_run(platforms, target_ids or [])

        results: list[dict[str, Any]] = []
        for target in resolved_targets:
            platform = target["platform"]
            adapter = self.adapters.get(platform)
            if not adapter:
                continue

            setting = self.db.get_platform_setting(platform)
            if setting and not setting["enabled"]:
                log_entry = {
                    "schedule_id": schedule_id,
                    "product_id": product_id,
                    "platform": platform,
                    "target_name": target["name"],
                    "target_identifier": target["target_identifier"],
                    "status": "failed",
                    "mode": "dry_run" if dry_run else "live",
                    "caption_sent": "",
                    "media_count": len(product.get("media_paths", [])),
                    "external_post_id": None,
                    "error_message": f"{platform.title()} is disabled in Platform Settings.",
                }
                self.db.create_post_log(log_entry)
                results.append(log_entry)
                continue

            caption = build_caption(product, platform, custom_caption_override)
            pub = await adapter.publish(
                target_name=target["name"],
                target_identifier=target["target_identifier"],
                caption=caption,
                media_paths=product.get("media_paths", []),
                config=(setting["config"] if setting else {}),
                dry_run=dry_run,
                preferences=preferences,
            )
            status = ("dry_run" if pub.mode == "dry_run" else "success") if pub.success else "failed"
            log_entry = {
                "schedule_id": schedule_id,
                "product_id": product_id,
                "platform": platform,
                "target_name": pub.target_name,
                "target_identifier": pub.target_identifier,
                "status": status,
                "mode": pub.mode,
                "caption_sent": caption,
                "media_count": len(product.get("media_paths", [])),
                "external_post_id": pub.external_post_id,
                "error_message": pub.error_message,
            }
            self.db.create_post_log(log_entry)
            results.append(log_entry)

        if schedule_id is not None:
            sched = self.db.get_schedule(schedule_id)
            if sched:
                job = self.scheduler.get_job(f"schedule_{schedule_id}") if self._started else None
                next_run = job.next_run_time.isoformat(timespec="seconds") if job and job.next_run_time else None
                self.db.update_schedule(
                    schedule_id,
                    {
                        "last_run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "next_run_at": next_run,
                    },
                )

        return {
            "product_id": product_id,
            "product_name": product["name"],
            "dry_run": dry_run,
            "total_deliveries": len(results),
            "succeeded": sum(1 for r in results if r["status"] in {"success", "dry_run"}),
            "failed": sum(1 for r in results if r["status"] == "failed"),
            "results": results,
        }

    async def _run_scheduled_job(self, schedule_id: int) -> None:
        sched = self.db.get_schedule(schedule_id)
        if not sched or not sched["active"]:
            return

        # If IG peak auto mode, refresh insights before or after so next day adapts to follower shifts
        if sched["schedule_mode"] == "ig_peak_auto":
            try:
                insights = await self.get_ig_peak_insights(refresh=True)
                rec_time = insights.get("recommended_time")
                if rec_time and rec_time != sched["time_of_day"]:
                    self.db.update_schedule(schedule_id, {"time_of_day": rec_time})
                    self.sync_scheduler_jobs()
            except Exception as exc:
                logger.warning("Failed refreshing IG peak insights for schedule %s: %s", schedule_id, exc)

        await self.execute_campaign(
            product_id=sched["product_id"],
            platforms=sched["platforms"],
            target_ids=sched["target_ids"],
            schedule_id=schedule_id,
            custom_caption_override=sched.get("custom_caption_override", ""),
        )

    def sync_scheduler_jobs(self) -> None:
        """Synchronize active schedules from SQLite into APScheduler."""
        if not self._started:
            return

        for job in self.scheduler.get_jobs():
            if job.id.startswith("schedule_"):
                self.scheduler.remove_job(job.id)

        default_tz = self.db.get_preferences().get("timezone", "Africa/Lagos")
        for sched in self.db.list_schedules():
            if not sched["active"]:
                self.db.update_schedule(sched["id"], {"next_run_at": None})
                continue

            time_str = (sched.get("time_of_day") or "08:00").strip()
            try:
                hour_str, minute_str = time_str.split(":", 1)
                hour = max(0, min(23, int(hour_str)))
                minute = max(0, min(59, int(minute_str)))
            except ValueError:
                hour, minute = 8, 0

            days = sched.get("days_of_week") or ["daily"]
            day_of_week = "*" if ("daily" in days or not days) else ",".join(days)
            tz = sched.get("timezone") or default_tz

            trigger = CronTrigger(hour=hour, minute=minute, day_of_week=day_of_week, timezone=tz)
            job = self.scheduler.add_job(
                self._run_scheduled_job,
                trigger=trigger,
                args=[sched["id"]],
                id=f"schedule_{sched['id']}",
                replace_existing=True,
                misfire_grace_time=300,
            )
            next_run = job.next_run_time.isoformat(timespec="seconds") if job.next_run_time else None
            self.db.update_schedule(sched["id"], {"next_run_at": next_run})
