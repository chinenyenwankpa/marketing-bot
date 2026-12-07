"""Builds formatted product marketing posts tailored to each social platform."""

from __future__ import annotations

from typing import Any


CURRENCY_SYMBOLS = {
    "USD": "$",
    "NGN": "₦",
    "EUR": "€",
    "GBP": "£",
    "CAD": "CA$",
}


def format_price(price: float, currency: str) -> str:
    symbol = CURRENCY_SYMBOLS.get(currency.upper(), f"{currency.upper()} ")
    if float(price).is_integer():
        return f"{symbol}{int(price):,}"
    return f"{symbol}{price:,.2f}"


def build_caption(
    product: dict[str, Any],
    platform: str,
    custom_override: str = "",
) -> str:
    """Format a product dictionary into a clean, ready-to-post marketing caption."""
    if custom_override and custom_override.strip():
        return custom_override.strip()

    name = product.get("name", "Featured Product").strip()
    category = product.get("category", "").strip()
    price = float(product.get("price", 0.0))
    currency = product.get("currency", "USD")
    colors = [c.strip() for c in product.get("colors", []) if str(c).strip()]
    specs = (product.get("specifications") or "").strip()
    description = (product.get("description") or "").strip()
    hashtags = (product.get("hashtags") or "").strip()

    lines: list[str] = []

    if platform == "telegram":
        lines.append(f"<b>{name}</b>")
        if category:
            lines.append(f"Category: {category}")
        lines.append(f"Price: <b>{format_price(price, currency)}</b>")
        if colors:
            lines.append(f"Available Colors: {', '.join(colors)}")
        if specs:
            lines.append("\n<b>Specifications:</b>")
            for spec_line in specs.splitlines():
                cleaned = spec_line.strip().lstrip("-•* ")
                if cleaned:
                    lines.append(f"• {cleaned}")
        if description:
            lines.append(f"\n{description}")
        if hashtags:
            lines.append(f"\n{hashtags}")
        lines.append("\nDM or reply to order now!")
        return "\n".join(lines).strip()

    # Plain/Unicode formatting for Instagram, Facebook, WhatsApp
    lines.append(f"✨ {name.upper()} ✨")
    if category:
        lines.append(f"🏷️ Category: {category}")
    lines.append(f"💰 Price: {format_price(price, currency)}")
    if colors:
        lines.append(f"🎨 Colors: {', '.join(colors)}")

    if specs:
        lines.append("\n📋 Specifications:")
        for spec_line in specs.splitlines():
            cleaned = spec_line.strip().lstrip("-•* ")
            if cleaned:
                lines.append(f"• {cleaned}")

    if description:
        lines.append(f"\n{description}")

    lines.append("\n📩 Send us a message to place your order!")

    if hashtags and platform in {"instagram", "facebook"}:
        lines.append(f"\n{hashtags}")

    return "\n".join(lines).strip()
