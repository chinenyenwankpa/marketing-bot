"""Optional Telegram Admin Bot listener so you can control your marketing bot directly from Telegram."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from app.database import Database
from app.scheduler import MarketingEngine

logger = logging.getLogger(__name__)


class TelegramAdminController:
    """Lightweight long-polling handler for admin commands (/status, /products, /post, /igpeak)."""

    def __init__(self, db: Database, engine: MarketingEngine) -> None:
        self.db = db
        self.engine = engine
        self._task: asyncio.Task[None] | None = None
        self._running = False
        self._offset = 0

    def start_if_configured(self) -> None:
        tg_setting = self.db.get_platform_setting("telegram") or {"config": {}, "enabled": False}
        token = (tg_setting["config"].get("bot_token") or "").strip()
        if token and tg_setting.get("enabled", True) and self._task is None:
            self._running = True
            self._task = asyncio.create_task(self._poll_loop())

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _poll_loop(self) -> None:
        while self._running:
            tg_setting = self.db.get_platform_setting("telegram") or {"config": {}, "enabled": False}
            token = (tg_setting["config"].get("bot_token") or "").strip()
            admin_raw = (tg_setting["config"].get("admin_ids") or "").strip()
            allowed_ids = {x.strip() for x in admin_raw.split(",") if x.strip()}

            if not token or not tg_setting.get("enabled", True):
                await asyncio.sleep(5)
                continue

            base = f"https://api.telegram.org/bot{token}"
            try:
                async with httpx.AsyncClient(timeout=35.0) as client:
                    resp = await client.get(
                        f"{base}/getUpdates",
                        params={"offset": self._offset, "timeout": 20},
                    )
                    data = resp.json()
                    if not data.get("ok"):
                        await asyncio.sleep(5)
                        continue

                    for upd in data.get("result", []):
                        self._offset = max(self._offset, int(upd["update_id"]) + 1)
                        msg = upd.get("message")
                        if not msg or "text" not in msg:
                            continue
                        sender_id = str(msg.get("from", {}).get("id", ""))
                        chat_id = str(msg["chat"]["id"])
                        text = msg["text"].strip()
                        if not text.startswith("/"):
                            continue
                        if allowed_ids and sender_id not in allowed_ids:
                            await client.post(
                                f"{base}/sendMessage",
                                json={"chat_id": chat_id, "text": "Unauthorized admin ID."},
                            )
                            continue
                        reply = await self._handle_command(text)
                        await client.post(
                            f"{base}/sendMessage",
                            json={"chat_id": chat_id, "text": reply, "parse_mode": "HTML"},
                        )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.debug("Telegram admin poll error: %s", exc)
                await asyncio.sleep(5)

    async def _handle_command(self, text: str) -> str:
        parts = text.split()
        cmd = parts[0].lower().split("@")[0]

        if cmd == "/start" or cmd == "/help":
            return (
                "<b>OmniPost Marketing Bot Admin</b>\n"
                "/status - Show mode, products, schedules\n"
                "/products - List products\n"
                "/igpeak - Show Instagram peak follower hours\n"
                "/post &lt;product_id&gt; - Post product immediately to default platforms"
            )

        if cmd == "/status":
            products = self.db.list_products()
            schedules = self.db.list_schedules()
            mode = "DRY-RUN" if self.db.is_dry_run() else "LIVE"
            return (
                f"<b>Status:</b> {mode}\n"
                f"Products: {len(products)}\n"
                f"Active Schedules: {sum(1 for s in schedules if s['active'])} / {len(schedules)}"
            )

        if cmd == "/products":
            products = self.db.list_products()
            if not products:
                return "No products added yet."
            lines = ["<b>Products:</b>"]
            for p in products[:15]:
                lines.append(f"• #{p['id']} <b>{p['name']}</b> ({p['currency']} {p['price']})")
            return "\n".join(lines)

        if cmd == "/igpeak":
            insights = await self.engine.get_ig_peak_insights(refresh=True)
            top = insights.get("top_hours", [])[:3]
            top_str = ", ".join(f"{h['label']} ({h['active_followers']} active)" for h in top)
            return (
                f"<b>Instagram Peak Activity ({insights['source']}):</b>\n"
                f"Best time: <b>{insights['recommended_time']}</b>\n"
                f"Top hours: {top_str}"
            )

        if cmd == "/post" and len(parts) >= 2:
            try:
                pid = int(parts[1])
            except ValueError:
                return "Usage: /post <product_id>"
            enabled_platforms = [
                s["platform"] for s in self.db.list_platform_settings() if s["enabled"]
            ]
            res = await self.engine.execute_campaign(
                product_id=pid,
                platforms=enabled_platforms,
            )
            return (
                f"Posted <b>{res['product_name']}</b> ({'DRY-RUN' if res['dry_run'] else 'LIVE'}):\n"
                f"Succeeded: {res['succeeded']} | Failed: {res['failed']}"
            )

        return "Unknown command. Send /help for options."
