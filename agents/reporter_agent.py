import os
import base64
import requests
from datetime import datetime, timedelta, timezone

def fetch_gumroad_metrics() -> dict:
    token = os.environ.get("GUMROAD_ACCESS_TOKEN")
    if not token:
        return {"status": "unconfigured", "total_sales_24h": 0, "revenue_usd": 0.0}

    since = (datetime.now(timezone.utc) - timedelta(hours=24)).strftime("%Y-%m-%d")
    res = requests.get(
        "https://api.gumroad.com/v2/sales",
        params={"access_token": token, "after": since},
        timeout=20
    )
    if res.status_code != 200:
        return {"status": f"error_{res.status_code}", "total_sales_24h": 0, "revenue_usd": 0.0}

    sales = res.json().get("sales", [])
    revenue_cents = sum(int(s.get("price", 0)) for s in sales if not s.get("refunded"))
    return {
        "status": "ok",
        "total_sales_24h": len(sales),
        "revenue_usd": round(revenue_cents / 100.0, 2)
    }

def _build_attachment(file_path: str) -> dict | None:
    if not file_path or not os.path.exists(file_path):
        return None
    with open(file_path, "rb") as f:
        encoded = base64.b64encode(f.read()).decode("utf-8")
    return {
        "filename": os.path.basename(file_path),
        "content": encoded
    }

def send_daily_report(product_res: dict, traffic_res: dict, sales_res: dict):
    resend_key = (os.environ.get("RESEND_API_KEY") or "").strip()
    report_to = (os.environ.get("REPORT_TO_EMAIL") or "").strip()

    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    live_url = product_res.get("short_url", "https://shawnsamuel.gumroad.com")
    edit_url = product_res.get("edit_url", "https://app.gumroad.com/products")
    article_url = traffic_res.get("url", "#")
    price_usd = product_res.get("price_usd", 7)
    tags = [str(t).strip() for t in (product_res.get("tags") or []) if str(t).strip()]
    tags_text = ", ".join(tags) if tags else "N/A"
    if tags:
        tags_pills_html = " ".join(
            f'<span style="display:inline-block;background:#eef2ff;color:#1e3a8a;border:1px solid #c7d2fe;border-radius:999px;padding:2px 9px;font-size:12px;margin:2px 3px 2px 0;">{t}</span>'
            for t in tags
        )
        tags_html_block = f'{tags_pills_html}<br/><span style="color:#555;font-size:12px;">Copy-paste: <code>{tags_text}</code></span>'
    else:
        tags_html_block = '<span style="color:#555;">N/A</span>'

    stats_parts = []
    if product_res.get("page_count"):
        stats_parts.append(f"{product_res['page_count']} pages")
    if product_res.get("chapter_count"):
        stats_parts.append(f"{product_res['chapter_count']} chapters")
    if product_res.get("table_count"):
        stats_parts.append(f"{product_res['table_count']} tables")
    if product_res.get("visual_count"):
        stats_parts.append(f"{product_res['visual_count']} visuals")
    if product_res.get("word_count"):
        stats_parts.append(f"~{product_res['word_count']:,} words")
    stats_line = " | ".join(stats_parts) if stats_parts else "N/A"

    attachments = []
    for key in ("pdf_path", "cover_path", "thumb_path"):
        att = _build_attachment(product_res.get(key))
        if att:
            attachments.append(att)

    text_body = f"""CLOUDPLAN DAILY CEO BRIEFING ({date_str} UTC)
Revenue (24h): ${sales_res.get('revenue_usd', 0.0):.2f} ({sales_res.get('total_sales_24h', 0)} sales)
Product: {product_res.get('title', 'N/A')} (${price_usd})
Gumroad Tags: {tags_text}
Quality Stats: {stats_line}
Status: {product_res.get('status')}
URL: {live_url}
Edit / Upload Files: {edit_url}
Attachments Included: {len(attachments)} (PDF, Cover, Thumbnail)
Traffic Article: {traffic_res.get('title', 'N/A')} ({article_url})
"""
    print(text_body)

    if not resend_key or not report_to:
        print("RESEND_API_KEY or REPORT_TO_EMAIL missing; skipped email dispatch.")
        return

    html_body = f"""
    <div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;max-width:600px;margin:0 auto;color:#111;line-height:1.6;">
      <h2 style="border-bottom:1px solid #eee;padding-bottom:8px;">CloudPlan Daily Launch ({date_str})</h2>
      <p><strong>1. Gumroad Sales (Last 24h):</strong> ${sales_res.get('revenue_usd', 0.0):.2f} ({sales_res.get('total_sales_24h', 0)} sales)</p>
      <p><strong>2. Today's Ebook:</strong> {product_res.get('title', 'N/A')} — <strong>${price_usd}</strong><br/>
      <span style="color:#059669;font-weight:600;">Edition Specs: {stats_line}</span><br/>
      <strong>Gumroad Tags:</strong> {tags_html_block}<br/>
      <span style="color:#555;">Draft URL: <a href="{live_url}">{live_url}</a></span><br/>
      <span style="color:#555;">Status: {product_res.get('status')}</span></p>
      <p style="background:#f3f4f6;padding:10px 14px;border-radius:6px;font-size:14px;">
        <strong>Attached to this email ({len(attachments)} files):</strong><br/>
        Download the <strong>PDF</strong>, <strong>1280x720 Cover</strong>, and <strong>600x600 Thumbnail</strong> below, click the button, upload them, and hit <strong>Publish</strong>.
      </p>
      <div style="margin:20px 0;">
        <a href="{edit_url}" style="background-color:#111;color:#fff;padding:12px 20px;text-decoration:none;border-radius:6px;font-weight:600;display:inline-block;">
          Open Draft &amp; Upload Files
        </a>
      </div>
      <p><strong>3. Marketing Article (Dev.to):</strong> {traffic_res.get('title', 'N/A')}<br/>
      <a href="{article_url}" style="color:#2563eb;">Read Published Article &rarr;</a></p>
    </div>
    """

    payload = {
        "from": "CloudPlan CEO <onboarding@resend.dev>",
        "to": [report_to],
        "subject": f"[CloudPlan Draft] {product_res.get('title', date_str)} (${price_usd})",
        "text": text_body,
        "html": html_body
    }
    if attachments:
        payload["attachments"] = attachments

    try:
        res = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {resend_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=30
        )
        if res.status_code in (200, 201):
            print(f"Daily email with {len(attachments)} attachments sent via Resend to {report_to}.")
        else:
            print(f"[ReporterAgent] Resend error: {res.status_code} {res.text}")
    except Exception as e:
        print(f"[ReporterAgent] Email dispatch failed (non-fatal): {e}")
