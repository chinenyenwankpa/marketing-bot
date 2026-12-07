"""FastAPI application entrypoint, REST API, media uploads, and dashboard serving."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.caption_builder import build_caption
from app.config import UPLOAD_DIR, ensure_directories
from app.database import PLATFORMS, Database
from app.scheduler import MarketingEngine
from app.telegram_control import TelegramAdminController

STATIC_DIR = Path(__file__).resolve().parent / "static"


class PreferencesUpdate(BaseModel):
    dry_run: bool | None = None
    timezone: str | None = None
    public_base_url: str | None = None


class PlatformSettingUpdate(BaseModel):
    enabled: bool = True
    config: dict[str, Any] = Field(default_factory=dict)


class ProductCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    category: str = "General"
    price: float = Field(default=0.0, ge=0.0)
    currency: str = "USD"
    colors: list[str] = Field(default_factory=list)
    specifications: str = ""
    description: str = ""
    hashtags: str = ""
    media_paths: list[str] = Field(default_factory=list)


class ProductUpdate(BaseModel):
    name: str | None = None
    category: str | None = None
    price: float | None = Field(default=None, ge=0.0)
    currency: str | None = None
    colors: list[str] | None = None
    specifications: str | None = None
    description: str | None = None
    hashtags: str | None = None
    media_paths: list[str] | None = None


class TargetCreate(BaseModel):
    platform: str
    name: str = Field(..., min_length=1, max_length=200)
    target_identifier: str = Field(..., min_length=1, max_length=200)
    selected_by_default: bool = True
    notes: str = ""


class ScheduleCreate(BaseModel):
    product_id: int
    name: str = Field(..., min_length=1, max_length=200)
    platforms: list[str] = Field(default_factory=list)
    target_ids: list[int] = Field(default_factory=list)
    schedule_mode: str = "daily_fixed"  # "daily_fixed" | "ig_peak_auto"
    time_of_day: str = "08:00"
    timezone: str | None = None
    days_of_week: list[str] = Field(default_factory=lambda: ["daily"])
    custom_caption_override: str = ""
    active: bool = True


class ScheduleUpdate(BaseModel):
    product_id: int | None = None
    name: str | None = None
    platforms: list[str] | None = None
    target_ids: list[int] | None = None
    schedule_mode: str | None = None
    time_of_day: str | None = None
    timezone: str | None = None
    days_of_week: list[str] | None = None
    custom_caption_override: str | None = None
    active: bool | None = None


class PublishNowRequest(BaseModel):
    product_id: int
    platforms: list[str] = Field(default_factory=list)
    target_ids: list[int] = Field(default_factory=list)
    custom_caption_override: str = ""


def _mask_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "••••" + value[-2:]
    return "••••" + value[-4:]


def _mask_platform_setting(setting: dict[str, Any]) -> dict[str, Any]:
    masked_cfg: dict[str, Any] = {}
    for k, v in setting.get("config", {}).items():
        if isinstance(v, str) and v and any(tok in k.lower() for tok in ("token", "secret", "key")):
            masked_cfg[k] = _mask_secret(v)
        else:
            masked_cfg[k] = v
    return {**setting, "config": masked_cfg}


def seed_demo_data(db: Database, engine: MarketingEngine) -> dict[str, Any]:
    """Populate a realistic demo product (leather handbag), targets, and schedules."""
    if db.list_products():
        return {"seeded": False, "message": "Catalog already has products."}

    bag = db.create_product(
        {
            "name": "Milan Quilted Leather Tote Bag",
            "category": "Handbags & Accessories",
            "price": 85.0,
            "currency": "USD",
            "colors": ["Classic Black", "Cognac Brown", "Ivory Cream"],
            "specifications": (
                "Material: Full-grain vegan pebble leather\n"
                "Dimensions: 34cm x 26cm x 13cm\n"
                "Closure: Magnetic snap + inner zip pocket\n"
                "Strap: Detachable & adjustable crossbody strap\n"
                "Warranty: 6-month hardware warranty"
            ),
            "description": (
                "Spacious everyday luxury tote built for work, brunch, and travel. "
                "Fits a 14-inch laptop, wallet, cosmetics, and water bottle effortlessly."
            ),
            "hashtags": "#LuxuryBags #HandbagDeals #ToteBag #FashionStore #DailyStyle",
            "media_paths": [],
        }
    )

    tg1 = db.create_target(
        {
            "platform": "telegram",
            "name": "Bag Deals VIP Group",
            "target_identifier": "-1001987654321",
            "selected_by_default": True,
            "notes": "Main wholesale & retail shoppers group",
        }
    )
    tg2 = db.create_target(
        {
            "platform": "telegram",
            "name": "Fashion Marketplace Channel",
            "target_identifier": "@fashion_deals_channel",
            "selected_by_default": True,
            "notes": "Public storefront channel",
        }
    )
    ig1 = db.create_target(
        {
            "platform": "instagram",
            "name": "Main Store Instagram (@mystore_bags)",
            "target_identifier": "ig_business_demo_001",
            "selected_by_default": True,
            "notes": "Instagram Business profile",
        }
    )
    fb1 = db.create_target(
        {
            "platform": "facebook",
            "name": "My Store Official Facebook Page",
            "target_identifier": "fb_page_demo_001",
            "selected_by_default": True,
            "notes": "Business Page",
        }
    )
    wa1 = db.create_target(
        {
            "platform": "whatsapp",
            "name": "Morning VIP Customers Broadcast",
            "target_identifier": "2348012345678",
            "selected_by_default": True,
            "notes": "Opted-in WhatsApp buyer",
        }
    )

    db.create_schedule(
        {
            "product_id": bag["id"],
            "name": "8 AM Morning Blast (Telegram, WhatsApp & Facebook)",
            "platforms": ["telegram", "whatsapp", "facebook"],
            "target_ids": [tg1["id"], tg2["id"], wa1["id"], fb1["id"]],
            "schedule_mode": "daily_fixed",
            "time_of_day": "08:00",
            "days_of_week": ["daily"],
            "active": True,
        }
    )
    db.create_schedule(
        {
            "product_id": bag["id"],
            "name": "IG Peak Follower Time Auto-Post",
            "platforms": ["instagram"],
            "target_ids": [ig1["id"]],
            "schedule_mode": "ig_peak_auto",
            "time_of_day": "20:00",
            "days_of_week": ["daily"],
            "active": True,
        }
    )
    engine.sync_scheduler_jobs()
    return {"seeded": True, "product_id": bag["id"]}


def create_app(db_path: Path | str | None = None, enable_telegram_polling: bool = True) -> FastAPI:
    ensure_directories()
    db = Database(db_path) if db_path else Database()
    engine = MarketingEngine(db)
    tg_admin = TelegramAdminController(db, engine)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        engine.start()
        if enable_telegram_polling:
            tg_admin.start_if_configured()
        try:
            yield
        finally:
            await tg_admin.stop()
            engine.shutdown()

    app = FastAPI(title="OmniPost Marketing Bot", version="1.0.0", lifespan=lifespan)
    app.state.db = db
    app.state.engine = engine
    app.state.tg_admin = tg_admin

    app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")
    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def serve_dashboard() -> FileResponse:
        index = STATIC_DIR / "index.html"
        if not index.exists():
            raise HTTPException(status_code=404, detail="Dashboard UI not found.")
        return FileResponse(index)

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"status": "ok", "dry_run": db.is_dry_run()}

    @app.get("/api/overview")
    async def overview() -> dict[str, Any]:
        products = db.list_products()
        targets = db.list_targets()
        schedules = db.list_schedules()
        logs = db.list_post_logs(limit=20)
        insights = await engine.get_ig_peak_insights(refresh=False)
        return {
            "preferences": db.get_preferences(),
            "dry_run": db.is_dry_run(),
            "counts": {
                "products": len(products),
                "targets": len(targets),
                "active_schedules": sum(1 for s in schedules if s["active"]),
                "total_schedules": len(schedules),
                "posts_logged": len(logs),
            },
            "ig_peak": {
                "recommended_time": insights["recommended_time"],
                "source": insights["source"],
            },
            "recent_logs": logs[:8],
        }

    # ---- Preferences ----

    @app.get("/api/preferences")
    async def get_preferences() -> dict[str, str]:
        return db.get_preferences()

    @app.put("/api/preferences")
    async def update_preferences(body: PreferencesUpdate) -> dict[str, str]:
        updates: dict[str, str] = {}
        if body.dry_run is not None:
            updates["dry_run"] = "true" if body.dry_run else "false"
        if body.timezone is not None:
            updates["timezone"] = body.timezone.strip()
        if body.public_base_url is not None:
            updates["public_base_url"] = body.public_base_url.strip().rstrip("/")
        prefs = db.set_preferences(updates)
        engine.sync_scheduler_jobs()
        return prefs

    # ---- Platforms ----

    @app.get("/api/platforms")
    async def list_platforms() -> list[dict[str, Any]]:
        return [_mask_platform_setting(s) for s in db.list_platform_settings()]

    @app.put("/api/platforms/{platform}")
    async def update_platform(platform: str, body: PlatformSettingUpdate) -> dict[str, Any]:
        if platform not in PLATFORMS:
            raise HTTPException(status_code=400, detail=f"Unsupported platform '{platform}'")
        updated = db.update_platform_setting(platform, body.enabled, body.config)
        if platform == "telegram" and enable_telegram_polling:
            tg_admin.start_if_configured()
        return _mask_platform_setting(updated)

    @app.post("/api/platforms/telegram/discover")
    async def discover_telegram_chats() -> dict[str, Any]:
        setting = db.get_platform_setting("telegram") or {"config": {}}
        token = (setting["config"].get("bot_token") or "").strip()
        if not token:
            raise HTTPException(
                status_code=400,
                detail="Enter and save your Telegram Bot Token first before discovering groups.",
            )
        chats = await engine.tg_adapter.discover_chats(token)
        return {"chats": chats}

    # ---- Instagram Peak Insights ----

    @app.get("/api/instagram/insights")
    async def instagram_insights(refresh: bool = Query(default=False)) -> dict[str, Any]:
        return await engine.get_ig_peak_insights(refresh=refresh)

    # ---- Products & Image Uploads ----

    @app.post("/api/products/upload-images")
    async def upload_images(files: list[UploadFile] = File(...)) -> dict[str, list[str]]:
        saved_paths: list[str] = []
        allowed_ext = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
        for upload in files:
            orig_name = upload.filename or "image.jpg"
            ext = Path(orig_name).suffix.lower()
            if ext not in allowed_ext:
                ext = ".jpg"
            filename = f"{uuid.uuid4().hex[:12]}{ext}"
            dest = UPLOAD_DIR / filename
            content = await upload.read()
            dest.write_bytes(content)
            saved_paths.append(f"/uploads/{filename}")
        return {"media_paths": saved_paths}

    @app.get("/api/products")
    async def list_products() -> list[dict[str, Any]]:
        return db.list_products()

    @app.post("/api/products")
    async def create_product(body: ProductCreate) -> dict[str, Any]:
        return db.create_product(body.model_dump())

    @app.put("/api/products/{product_id}")
    async def update_product(product_id: int, body: ProductUpdate) -> dict[str, Any]:
        payload = {k: v for k, v in body.model_dump().items() if v is not None}
        updated = db.update_product(product_id, payload)
        if not updated:
            raise HTTPException(status_code=404, detail="Product not found")
        return updated

    @app.delete("/api/products/{product_id}")
    async def delete_product(product_id: int) -> dict[str, bool]:
        if not db.delete_product(product_id):
            raise HTTPException(status_code=404, detail="Product not found")
        engine.sync_scheduler_jobs()
        return {"deleted": True}

    @app.post("/api/products/{product_id}/preview-caption")
    async def preview_caption(product_id: int, platform: str = Query(default="telegram")) -> dict[str, str]:
        product = db.get_product(product_id)
        if not product:
            raise HTTPException(status_code=404, detail="Product not found")
        if platform not in PLATFORMS:
            raise HTTPException(status_code=400, detail="Invalid platform")
        return {"platform": platform, "caption": build_caption(product, platform)}

    # ---- Targets ----

    @app.get("/api/targets")
    async def list_targets(platform: str | None = None) -> list[dict[str, Any]]:
        return db.list_targets(platform=platform)

    @app.post("/api/targets")
    async def create_target(body: TargetCreate) -> dict[str, Any]:
        if body.platform not in PLATFORMS:
            raise HTTPException(status_code=400, detail=f"Invalid platform '{body.platform}'")
        return db.create_target(body.model_dump())

    @app.delete("/api/targets/{target_id}")
    async def delete_target(target_id: int) -> dict[str, bool]:
        if not db.delete_target(target_id):
            raise HTTPException(status_code=404, detail="Target not found")
        return {"deleted": True}

    # ---- Schedules ----

    @app.get("/api/schedules")
    async def list_schedules() -> list[dict[str, Any]]:
        return db.list_schedules()

    @app.post("/api/schedules")
    async def create_schedule(body: ScheduleCreate) -> dict[str, Any]:
        if not db.get_product(body.product_id):
            raise HTTPException(status_code=404, detail="Referenced product not found")
        data = body.model_dump()
        if data["schedule_mode"] == "ig_peak_auto":
            insights = await engine.get_ig_peak_insights(refresh=False)
            data["time_of_day"] = insights["recommended_time"]
        created = db.create_schedule(data)
        engine.sync_scheduler_jobs()
        return db.get_schedule(created["id"]) or created

    @app.put("/api/schedules/{schedule_id}")
    async def update_schedule(schedule_id: int, body: ScheduleUpdate) -> dict[str, Any]:
        payload = {k: v for k, v in body.model_dump().items() if v is not None}
        if payload.get("schedule_mode") == "ig_peak_auto" and "time_of_day" not in payload:
            insights = await engine.get_ig_peak_insights(refresh=False)
            payload["time_of_day"] = insights["recommended_time"]
        updated = db.update_schedule(schedule_id, payload)
        if not updated:
            raise HTTPException(status_code=404, detail="Schedule not found")
        engine.sync_scheduler_jobs()
        return db.get_schedule(schedule_id) or updated

    @app.delete("/api/schedules/{schedule_id}")
    async def delete_schedule(schedule_id: int) -> dict[str, bool]:
        if not db.delete_schedule(schedule_id):
            raise HTTPException(status_code=404, detail="Schedule not found")
        engine.sync_scheduler_jobs()
        return {"deleted": True}

    @app.post("/api/schedules/{schedule_id}/run-now")
    async def run_schedule_now(schedule_id: int) -> dict[str, Any]:
        sched = db.get_schedule(schedule_id)
        if not sched:
            raise HTTPException(status_code=404, detail="Schedule not found")
        return await engine.execute_campaign(
            product_id=sched["product_id"],
            platforms=sched["platforms"],
            target_ids=sched["target_ids"],
            schedule_id=schedule_id,
            custom_caption_override=sched.get("custom_caption_override", ""),
        )

    # ---- Publish Now & Logs & Demo Seed ----

    @app.post("/api/publish-now")
    async def publish_now(body: PublishNowRequest) -> dict[str, Any]:
        if not body.platforms:
            raise HTTPException(status_code=400, detail="Select at least one platform.")
        try:
            return await engine.execute_campaign(
                product_id=body.product_id,
                platforms=body.platforms,
                target_ids=body.target_ids,
                custom_caption_override=body.custom_caption_override,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/logs")
    async def list_logs(limit: int = Query(default=100, ge=1, le=500)) -> list[dict[str, Any]]:
        return db.list_post_logs(limit=limit)

    @app.post("/api/seed-demo")
    async def api_seed_demo() -> dict[str, Any]:
        return seed_demo_data(db, engine)

    return app


app = create_app()
