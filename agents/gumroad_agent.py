import os
import requests

def create_and_publish_gumroad_product(title: str, description: str, price_usd: int = 15, pdf_path: str = None) -> dict:
    token = (os.environ.get("GUMROAD_ACCESS_TOKEN") or "").strip()
    if not token:
        return {"status": "skipped", "reason": "GUMROAD_ACCESS_TOKEN missing"}

    price_cents = int(price_usd) * 100

    try:
        # 1. Create and publish the product listing
        res = requests.post(
            "https://api.gumroad.com/v2/products",
            data={
                "access_token": token,
                "native_type": "digital",
                "name": title,
                "description": description,
                "price": price_cents,
                "price_currency_type": "usd",
                "published": "true"
            },
            timeout=30
        )

        if res.status_code not in (200, 201) or not res.json().get("success"):
            return {"status": "error", "code": res.status_code, "error": res.text[:250]}

        product = res.json().get("product", {})
        product_id = product.get("id", "")
        custom_permalink = product.get("custom_permalink", "")
        short_url = product.get("short_url") or f"https://shawnsamuel.gumroad.com/l/{custom_permalink}"
        edit_url = f"https://app.gumroad.com/products/{product_id}/edit"

        return {
            "status": "published",
            "product_id": product_id,
            "short_url": short_url,
            "edit_url": edit_url,
            "pdf_path": pdf_path
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}
