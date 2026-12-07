# OmniPost — Multi-Platform Python Marketing Bot

An all-in-one local web app and scheduler to automate your product marketing across **Telegram**, **Instagram**, **Facebook**, and **WhatsApp**.

## Features

- **Product Catalog & Multi-Photo Uploads**: Add products (e.g., handbags, shoes, electronics) with multiple photos, price, currency, available colors, specifications, description, and hashtags.
- **Selective Platform & Group Targeting**: Choose which platforms (`Telegram`, `Instagram`, `Facebook`, `WhatsApp`) and which specific groups/channels/pages/recipients to post to.
- **Automated Daily Scheduling**:
  - **Fixed Time of Day**: Schedule daily posts at any exact time (e.g., `08:00` every morning on WhatsApp, Telegram, and Facebook).
  - **Instagram Peak Follower Time (Auto)**: Queries the Instagram Graph API (`online_followers` insights) to detect when your followers are most active and automatically schedules your Instagram post for that peak hour.
- **Multi-Photo Publishing**:
  - **Telegram**: Sends multi-photo albums (`sendMediaGroup`) or single photos (`sendPhoto`) to selected groups/channels, plus a **Discover Groups** tool and optional Telegram admin commands (`/status`, `/products`, `/igpeak`, `/post <id>`).
  - **Instagram**: Publishes single images or multi-image carousels to Instagram Business/Creator accounts via the Meta Graph API.
  - **Facebook**: Publishes single-photo or multi-photo posts to your Facebook Page.
  - **WhatsApp**: Uploads local product photos and sends them to opted-in recipients via the official WhatsApp Cloud API.
- **Safe Dry-Run Mode**: Enabled by default so you can test products, captions, schedules, and delivery logs without accidentally posting live until you add your API keys.

## Quick Start

1. Copy `.env.example` to `.env` (optional — you can also enter API keys directly in the **Platform Connections** tab in the app):
   ```powershell
   Copy-Item .env.example .env
   ```
2. Start the app:
   ```powershell
   .\.venv\Scripts\python.exe launcher.py --seed
   ```
   This starts the server on `http://127.0.0.1:8000` and opens the dashboard in your browser.

## Platform API Notes

- **Telegram**: Create a bot via `@BotFather`, paste the token in **Platform Connections**, add the bot to your groups/channels as an admin, and click **Scan Bot Updates** in **Groups & Targets**.
- **Instagram & Facebook**: Uses the official Meta Graph API (requires an Instagram Business/Creator account linked to a Facebook Page). Because Meta's Instagram API fetches images by URL, set `Public Base URL` (e.g. an `ngrok` or Cloudflare Tunnel HTTPS URL pointing to your running app) when posting local photos live to Instagram.
- **WhatsApp**: Uses the official WhatsApp Cloud API (Meta Business).
