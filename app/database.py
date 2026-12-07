"""SQLite persistence layer for products, targets, schedules, platform settings, and logs."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app.config import DB_PATH, settings

PLATFORMS = ("telegram", "instagram", "facebook", "whatsapp")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Thread-safe SQLite database wrapper for the marketing bot."""

    def __init__(self, db_path: Path | str = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()
        self.seed_default_platform_settings()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS app_preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS platform_settings (
                    platform TEXT PRIMARY KEY,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    config_json TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS products (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'General',
                    price REAL NOT NULL DEFAULT 0.0,
                    currency TEXT NOT NULL DEFAULT 'USD',
                    colors_json TEXT NOT NULL DEFAULT '[]',
                    specifications TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    hashtags TEXT NOT NULL DEFAULT '',
                    media_paths_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS targets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    platform TEXT NOT NULL,
                    name TEXT NOT NULL,
                    target_identifier TEXT NOT NULL,
                    selected_by_default INTEGER NOT NULL DEFAULT 1,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS schedules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    platforms_json TEXT NOT NULL DEFAULT '[]',
                    target_ids_json TEXT NOT NULL DEFAULT '[]',
                    schedule_mode TEXT NOT NULL DEFAULT 'daily_fixed',
                    time_of_day TEXT NOT NULL DEFAULT '08:00',
                    timezone TEXT NOT NULL DEFAULT 'Africa/Lagos',
                    days_of_week_json TEXT NOT NULL DEFAULT '["daily"]',
                    custom_caption_override TEXT NOT NULL DEFAULT '',
                    active INTEGER NOT NULL DEFAULT 1,
                    last_run_at TEXT,
                    next_run_at TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS post_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    schedule_id INTEGER REFERENCES schedules(id) ON DELETE SET NULL,
                    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
                    platform TEXT NOT NULL,
                    target_name TEXT NOT NULL,
                    target_identifier TEXT NOT NULL,
                    status TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    caption_sent TEXT NOT NULL,
                    media_count INTEGER NOT NULL DEFAULT 0,
                    external_post_id TEXT,
                    error_message TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ig_insights_cache (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    hour_of_day INTEGER NOT NULL,
                    active_followers INTEGER NOT NULL,
                    source TEXT NOT NULL,
                    fetched_at TEXT NOT NULL
                );
                """
            )

    def seed_default_platform_settings(self) -> None:
        now = utc_now_iso()
        defaults: dict[str, dict[str, Any]] = {
            "telegram": {
                "bot_token": settings.telegram_bot_token,
                "admin_ids": settings.telegram_admin_ids,
            },
            "instagram": {
                "access_token": settings.meta_access_token,
                "ig_business_account_id": settings.instagram_business_account_id,
                "graph_api_version": settings.meta_graph_api_version,
            },
            "facebook": {
                "access_token": settings.meta_access_token,
                "page_id": settings.facebook_page_id,
                "graph_api_version": settings.meta_graph_api_version,
            },
            "whatsapp": {
                "access_token": settings.whatsapp_access_token,
                "phone_number_id": settings.whatsapp_phone_number_id,
                "default_template": settings.whatsapp_default_template,
                "graph_api_version": settings.meta_graph_api_version,
            },
        }
        with self.connect() as conn:
            for platform, cfg in defaults.items():
                existing = conn.execute(
                    "SELECT platform FROM platform_settings WHERE platform = ?",
                    (platform,),
                ).fetchone()
                if not existing:
                    conn.execute(
                        """
                        INSERT INTO platform_settings (platform, enabled, config_json, updated_at)
                        VALUES (?, 1, ?, ?)
                        """,
                        (platform, json.dumps(cfg), now),
                    )
            for pref_key, pref_val in {
                "dry_run": "true" if settings.dry_run else "false",
                "timezone": settings.timezone,
                "public_base_url": settings.public_base_url,
            }.items():
                existing_pref = conn.execute(
                    "SELECT key FROM app_preferences WHERE key = ?", (pref_key,)
                ).fetchone()
                if not existing_pref:
                    conn.execute(
                        "INSERT INTO app_preferences (key, value, updated_at) VALUES (?, ?, ?)",
                        (pref_key, pref_val, now),
                    )

    # ---- App Preferences ----

    def get_preferences(self) -> dict[str, str]:
        with self.connect() as conn:
            rows = conn.execute("SELECT key, value FROM app_preferences").fetchall()
            return {r["key"]: r["value"] for r in rows}

    def set_preferences(self, updates: dict[str, str]) -> dict[str, str]:
        now = utc_now_iso()
        with self.connect() as conn:
            for k, v in updates.items():
                conn.execute(
                    """
                    INSERT INTO app_preferences (key, value, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                    """,
                    (k, str(v), now),
                )
        return self.get_preferences()

    def is_dry_run(self) -> bool:
        prefs = self.get_preferences()
        return prefs.get("dry_run", "true").lower() in {"1", "true", "yes", "on"}

    # ---- Platform Settings ----

    def list_platform_settings(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT platform, enabled, config_json, updated_at FROM platform_settings ORDER BY platform"
            ).fetchall()
            return [
                {
                    "platform": r["platform"],
                    "enabled": bool(r["enabled"]),
                    "config": json.loads(r["config_json"] or "{}"),
                    "updated_at": r["updated_at"],
                }
                for r in rows
            ]

    def get_platform_setting(self, platform: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT platform, enabled, config_json, updated_at FROM platform_settings WHERE platform = ?",
                (platform,),
            ).fetchone()
            if not row:
                return None
            return {
                "platform": row["platform"],
                "enabled": bool(row["enabled"]),
                "config": json.loads(row["config_json"] or "{}"),
                "updated_at": row["updated_at"],
            }

    def update_platform_setting(
        self, platform: str, enabled: bool, config: dict[str, Any]
    ) -> dict[str, Any]:
        now = utc_now_iso()
        existing = self.get_platform_setting(platform)
        merged_config = existing["config"] if existing else {}
        for k, v in config.items():
            # Preserve existing secret if UI sends masked placeholder
            if isinstance(v, str) and v.startswith("••••"):
                continue
            merged_config[k] = v

        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO platform_settings (platform, enabled, config_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(platform) DO UPDATE SET
                    enabled = excluded.enabled,
                    config_json = excluded.config_json,
                    updated_at = excluded.updated_at
                """,
                (platform, int(enabled), json.dumps(merged_config), now),
            )
        return self.get_platform_setting(platform)  # type: ignore[return-value]

    # ---- Products ----

    @staticmethod
    def _row_to_product(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "category": row["category"],
            "price": row["price"],
            "currency": row["currency"],
            "colors": json.loads(row["colors_json"] or "[]"),
            "specifications": row["specifications"],
            "description": row["description"],
            "hashtags": row["hashtags"],
            "media_paths": json.loads(row["media_paths_json"] or "[]"),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_products(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM products ORDER BY id DESC").fetchall()
            return [self._row_to_product(r) for r in rows]

    def get_product(self, product_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
            return self._row_to_product(row) if row else None

    def create_product(self, data: dict[str, Any]) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO products (
                    name, category, price, currency, colors_json,
                    specifications, description, hashtags, media_paths_json,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["name"],
                    data.get("category", "General"),
                    float(data.get("price", 0.0)),
                    data.get("currency", "USD"),
                    json.dumps(data.get("colors", [])),
                    data.get("specifications", ""),
                    data.get("description", ""),
                    data.get("hashtags", ""),
                    json.dumps(data.get("media_paths", [])),
                    now,
                    now,
                ),
            )
            product_id = cur.lastrowid
        return self.get_product(int(product_id))  # type: ignore[return-value]

    def update_product(self, product_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
        existing = self.get_product(product_id)
        if not existing:
            return None
        now = utc_now_iso()
        merged = {**existing, **data}
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE products SET
                    name = ?, category = ?, price = ?, currency = ?,
                    colors_json = ?, specifications = ?, description = ?,
                    hashtags = ?, media_paths_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    merged["name"],
                    merged["category"],
                    float(merged["price"]),
                    merged["currency"],
                    json.dumps(merged["colors"]),
                    merged["specifications"],
                    merged["description"],
                    merged["hashtags"],
                    json.dumps(merged["media_paths"]),
                    now,
                    product_id,
                ),
            )
        return self.get_product(product_id)

    def delete_product(self, product_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
            return cur.rowcount > 0

    # ---- Targets (Groups / Channels / Pages / Broadcast Contacts) ----

    @staticmethod
    def _row_to_target(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "platform": row["platform"],
            "name": row["name"],
            "target_identifier": row["target_identifier"],
            "selected_by_default": bool(row["selected_by_default"]),
            "notes": row["notes"],
            "created_at": row["created_at"],
        }

    def list_targets(self, platform: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if platform:
                rows = conn.execute(
                    "SELECT * FROM targets WHERE platform = ? ORDER BY id DESC",
                    (platform,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM targets ORDER BY platform, id DESC").fetchall()
            return [self._row_to_target(r) for r in rows]

    def get_target(self, target_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM targets WHERE id = ?", (target_id,)).fetchone()
            return self._row_to_target(row) if row else None

    def create_target(self, data: dict[str, Any]) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO targets (platform, name, target_identifier, selected_by_default, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    data["platform"],
                    data["name"],
                    data["target_identifier"],
                    int(data.get("selected_by_default", True)),
                    data.get("notes", ""),
                    now,
                ),
            )
            target_id = cur.lastrowid
        return self.get_target(int(target_id))  # type: ignore[return-value]

    def delete_target(self, target_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM targets WHERE id = ?", (target_id,))
            return cur.rowcount > 0

    # ---- Schedules ----

    @staticmethod
    def _row_to_schedule(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "product_id": row["product_id"],
            "name": row["name"],
            "platforms": json.loads(row["platforms_json"] or "[]"),
            "target_ids": json.loads(row["target_ids_json"] or "[]"),
            "schedule_mode": row["schedule_mode"],
            "time_of_day": row["time_of_day"],
            "timezone": row["timezone"],
            "days_of_week": json.loads(row["days_of_week_json"] or '["daily"]'),
            "custom_caption_override": row["custom_caption_override"],
            "active": bool(row["active"]),
            "last_run_at": row["last_run_at"],
            "next_run_at": row["next_run_at"],
            "created_at": row["created_at"],
        }

    def list_schedules(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM schedules ORDER BY id DESC").fetchall()
            return [self._row_to_schedule(r) for r in rows]

    def get_schedule(self, schedule_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM schedules WHERE id = ?", (schedule_id,)).fetchone()
            return self._row_to_schedule(row) if row else None

    def create_schedule(self, data: dict[str, Any]) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO schedules (
                    product_id, name, platforms_json, target_ids_json,
                    schedule_mode, time_of_day, timezone, days_of_week_json,
                    custom_caption_override, active, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(data["product_id"]),
                    data["name"],
                    json.dumps(data.get("platforms", [])),
                    json.dumps(data.get("target_ids", [])),
                    data.get("schedule_mode", "daily_fixed"),
                    data.get("time_of_day", "08:00"),
                    data.get("timezone", self.get_preferences().get("timezone", settings.timezone)),
                    json.dumps(data.get("days_of_week", ["daily"])),
                    data.get("custom_caption_override", ""),
                    int(data.get("active", True)),
                    now,
                ),
            )
            schedule_id = cur.lastrowid
        return self.get_schedule(int(schedule_id))  # type: ignore[return-value]

    def update_schedule(self, schedule_id: int, data: dict[str, Any]) -> dict[str, Any] | None:
        existing = self.get_schedule(schedule_id)
        if not existing:
            return None
        merged = {**existing, **data}
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE schedules SET
                    product_id = ?, name = ?, platforms_json = ?, target_ids_json = ?,
                    schedule_mode = ?, time_of_day = ?, timezone = ?, days_of_week_json = ?,
                    custom_caption_override = ?, active = ?, last_run_at = ?, next_run_at = ?
                WHERE id = ?
                """,
                (
                    int(merged["product_id"]),
                    merged["name"],
                    json.dumps(merged["platforms"]),
                    json.dumps(merged["target_ids"]),
                    merged["schedule_mode"],
                    merged["time_of_day"],
                    merged["timezone"],
                    json.dumps(merged["days_of_week"]),
                    merged["custom_caption_override"],
                    int(merged["active"]),
                    merged.get("last_run_at"),
                    merged.get("next_run_at"),
                    schedule_id,
                ),
            )
        return self.get_schedule(schedule_id)

    def delete_schedule(self, schedule_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,))
            return cur.rowcount > 0

    # ---- Post Logs ----

    def create_post_log(self, data: dict[str, Any]) -> int:
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO post_logs (
                    schedule_id, product_id, platform, target_name, target_identifier,
                    status, mode, caption_sent, media_count, external_post_id,
                    error_message, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data.get("schedule_id"),
                    data.get("product_id"),
                    data["platform"],
                    data["target_name"],
                    data["target_identifier"],
                    data["status"],
                    data["mode"],
                    data["caption_sent"],
                    int(data.get("media_count", 0)),
                    data.get("external_post_id"),
                    data.get("error_message"),
                    now,
                ),
            )
            return int(cur.lastrowid)

    def list_post_logs(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT pl.*, p.name AS product_name
                FROM post_logs pl
                LEFT JOIN products p ON p.id = pl.product_id
                ORDER BY pl.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ---- Instagram Insights Cache ----

    def save_ig_insights(self, hourly_rows: list[dict[str, Any]], source: str) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute("DELETE FROM ig_insights_cache")
            for item in hourly_rows:
                conn.execute(
                    """
                    INSERT INTO ig_insights_cache (hour_of_day, active_followers, source, fetched_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (int(item["hour_of_day"]), int(item["active_followers"]), source, now),
                )

    def get_ig_insights(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT hour_of_day, active_followers, source, fetched_at FROM ig_insights_cache ORDER BY hour_of_day ASC"
            ).fetchall()
            return [dict(r) for r in rows]
