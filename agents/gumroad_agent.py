import os
import requests
import markdown

def markdown_to_clean_html(md_text: str) -> str:
    html = markdown.markdown(md_text, extensions=["extra", "sane_lists"])
    return f'<div style="font-family:-apple-system,Segoe UI,Roboto,sans-serif;line-height:1.65;color:#111;">{html}</div>'

def create_gumroad_draft(
    title: str,
    description_md: str,
    custom_permalink: str,
    price_usd: int = 7
) -> dict:
    token = (os.environ.get("GUMROAD_ACCESS_TOKEN") or "").strip()
    if not token:
        return {"status": "skipped", "reason": "GUMROAD_ACCESS_TOKEN missing"}

    # Strictly clamp price between $4 and $10
    safe_price = max(4, min(10, int(price_usd)))
    price_cents = safe_price * 100
    description_html = markdown_to_clean_html(description_md)

    try:
        res = requests.post(
            "https://api.gumroad.com/v2/products",
            data={
                "access_token": token,
                "native_type": "digital",
                "name": title,
                "description": description_html,
                "custom_permalink": custom_permalink,
                "price": price_cents,
                "price_currency_type": "usd",
                # Kept false so no customer buys an empty page before PDF is attached
                "published": "false"
            },
            timeout=30
        )

        if res.status_code not in (200, 201) or not res.json().get("success"):
            return {"status": "error", "code": res.status_code, "error": res.text[:250]}

        product = res.json().get("product", {})
        product_id = product.get("id", "")
        permalink = product.get("custom_permalink") or custom_permalink
        short_url = product.get("short_url") or f"https://shawnsamuel.gumroad.com/l/{permalink}"
        edit_url = f"https://app.gumroad.com/products/{product_id}/edit"

        return {
            "status": "draft_created",
            "product_id": product_id,
            "price_usd": safe_price,
            "custom_permalink": permalink,
            "short_url": short_url,
            "edit_url": edit_url
        }
    except Exception as e:
        return {"status": "error", "error": str(e)}
