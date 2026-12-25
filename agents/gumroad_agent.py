import os
import requests

def create_gumroad_draft(title: str, description: str, price_usd: int, tags: list) -> dict:
    token = (os.environ.get("GUMROAD_ACCESS_TOKEN") or "").strip()
    if not token:
        return {"status": "skipped", "reason": "GUMROAD_ACCESS_TOKEN missing"}

    # Gumroad API expects price in cents
    price_cents = int(price_usd) * 100

    res = requests.post(
        "https://api.gumroad.com/v2/products",
        data={
            "access_token": token,
            "native_type": "digital",
            "name": title,
            "description": description,
            "price": price_cents,
            "price_currency_type": "usd",
            "published": "false"  # Draft mode so you approve & attach PDF before going live
        },
        timeout=30
    )

    if res.status_code in (200, 201) and res.json().get("success"):
        product = res.json().get("product", {})
        return {
            "status": "draft_created",
            "product_id": product.get("id"),
            "short_url": product.get("short_url") or f"https://shawnsamuel.gumroad.com/l/{product.get('custom_permalink', '')}",
            "edit_url": f"https://app.gumroad.com/products/{product.get('id')}/edit"
        }

    return {"status": "error", "code": res.status_code, "error": res.text[:250]}
