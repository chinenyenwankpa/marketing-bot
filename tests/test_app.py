"""End-to-end tests for OmniPost Marketing Bot API, scheduler, adapters, and IG peak analyzer."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.adapters.instagram_adapter import InstagramAdapter
from app.caption_builder import build_caption
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("app.main.UPLOAD_DIR", upload_dir)
    monkeypatch.setattr("app.adapters.base.UPLOAD_DIR", upload_dir)
    db_path = tmp_path / "test_marketing.db"
    app = create_app(db_path=db_path, enable_telegram_polling=False)
    with TestClient(app) as test_client:
        yield test_client


def test_dashboard_and_health(client: TestClient) -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "OmniPost" in resp.text

    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["dry_run"] is True


def test_product_upload_and_caption_formatting(client: TestClient) -> None:
    # Upload two sample images
    up = client.post(
        "/api/products/upload-images",
        files=[
            ("files", ("bag1.jpg", b"fake-jpeg-1", "image/jpeg")),
            ("files", ("bag2.png", b"fake-png-2", "image/png")),
        ],
    )
    assert up.status_code == 200
    media_paths = up.json()["media_paths"]
    assert len(media_paths) == 2

    # Create product
    prod_resp = client.post(
        "/api/products",
        json={
            "name": "Executive Leather Bag",
            "category": "Bags",
            "price": 120.0,
            "currency": "USD",
            "colors": ["Black", "Tan"],
            "specifications": "Material: Genuine leather\nSize: 38cm x 28cm",
            "description": "Sleek work tote.",
            "hashtags": "#Bags #Fashion",
            "media_paths": media_paths,
        },
    )
    assert prod_resp.status_code == 200
    product = prod_resp.json()
    assert product["id"] > 0
    assert len(product["media_paths"]) == 2

    # Verify captions differ properly for Telegram vs Instagram vs WhatsApp
    tg_cap = build_caption(product, "telegram")
    ig_cap = build_caption(product, "instagram")
    wa_cap = build_caption(product, "whatsapp")

    assert "<b>Executive Leather Bag</b>" in tg_cap
    assert "$120" in tg_cap
    assert "#Bags" in ig_cap
    assert "#Bags" not in wa_cap  # WhatsApp stays clean without IG hashtags


def test_targets_schedules_and_multi_platform_dry_run(client: TestClient) -> None:
    seed_resp = client.post("/api/seed-demo")
    assert seed_resp.status_code == 200
    assert seed_resp.json()["seeded"] is True

    products = client.get("/api/products").json()
    assert len(products) == 1
    product_id = products[0]["id"]

    targets = client.get("/api/targets").json()
    assert len(targets) == 5

    # Run quick blast across all 4 platforms in dry-run mode
    pub = client.post(
        "/api/publish-now",
        json={
            "product_id": product_id,
            "platforms": ["telegram", "instagram", "facebook", "whatsapp"],
            "target_ids": [t["id"] for t in targets],
        },
    )
    assert pub.status_code == 200
    result = pub.json()
    assert result["dry_run"] is True
    assert result["total_deliveries"] == 5
    assert result["succeeded"] == 5
    assert result["failed"] == 0

    # Verify IG peak auto schedule was created and has a next_run_at
    schedules = client.get("/api/schedules").json()
    assert len(schedules) == 2
    ig_sched = next(s for s in schedules if s["schedule_mode"] == "ig_peak_auto")
    assert ig_sched["time_of_day"] == "20:00"
    assert ig_sched["next_run_at"] is not None

    # Execute a scheduled job manually via API
    run_res = client.post(f"/api/schedules/{ig_sched['id']}/run-now")
    assert run_res.status_code == 200
    assert run_res.json()["succeeded"] == 1

    logs = client.get("/api/logs").json()
    assert len(logs) == 6


def test_live_mode_reports_missing_credentials_cleanly(client: TestClient) -> None:
    client.post("/api/seed-demo")
    product_id = client.get("/api/products").json()[0]["id"]

    # Switch to live mode without adding tokens
    pref_res = client.put("/api/preferences", json={"dry_run": False})
    assert pref_res.status_code == 200

    pub = client.post(
        "/api/publish-now",
        json={
            "product_id": product_id,
            "platforms": ["telegram", "instagram", "facebook", "whatsapp"],
        },
    )
    assert pub.status_code == 200
    data = pub.json()
    assert data["dry_run"] is False
    assert data["failed"] == data["total_deliveries"]
    for item in data["results"]:
        assert item["status"] == "failed"
        assert item["error_message"]


@pytest.mark.anyio
async def test_instagram_live_peak_insights_parsing() -> None:
    adapter = InstagramAdapter()
    mock_payload = {
        "data": [
            {
                "name": "online_followers",
                "period": "lifetime",
                "values": [
                    {
                        "value": {
                            "8": 150,
                            "14": 220,
                            "19": 610,
                            "21": 490,
                        }
                    }
                ],
            }
        ]
    }

    class FakeResp:
        def json(self):
            return mock_payload

    with patch("app.adapters.instagram_adapter.httpx.AsyncClient.get", new=AsyncMock(return_value=FakeResp())):
        res = await adapter.fetch_peak_activity(
            config={"access_token": "tok", "ig_business_account_id": "178414000"},
            dry_run=False,
        )

    assert res["source"] == "live_api"
    assert res["recommended_time"] == "19:00"
    assert res["recommended_hour"] == 19
    assert res["top_hours"][0]["active_followers"] == 610
