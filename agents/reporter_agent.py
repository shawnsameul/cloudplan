import os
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

def send_daily_report(product_res: dict, traffic_res: dict, sales_res: dict):
    resend_key = (os.environ.get("RESEND_API_KEY") or "").strip()
    report_to = (os.environ.get("REPORT_TO_EMAIL") or "").strip()

    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    live_url = product_res.get("short_url", "https://shawnsamuel.gumroad.com")
    edit_url = product_res.get("edit_url", "https://app.gumroad.com/products")
    article_url = traffic_res.get("url", "#")

    text_body = f"""CLOUDPLAN DAILY CEO BRIEFING ({date_str} UTC)
Revenue (24h): ${sales_res.get('revenue_usd', 0.0):.2f} ({sales_res.get('total_sales_24h', 0)} sales)
Product: {product_res.get('title', 'N/A')}
Status: {product_res.get('status')}
Review Live Page: {live_url}
Edit / Attach PDF: {edit_url}
Traffic Article: {traffic_res.get('title', 'N/A')} ({article_url})
"""
    print(text_body)

    if not resend_key or not report_to:
        print("RESEND_API_KEY or REPORT_TO_EMAIL missing; skipped email dispatch.")
        return

    html_body = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 600px; margin: 0 auto; color: #111; line-height: 1.5;">
      <h2 style="border-bottom: 1px solid #eee; padding-bottom: 8px;">CloudPlan Daily CEO Briefing ({date_str})</h2>
      
      <p><strong>1. Gumroad Sales (Last 24h):</strong> ${sales_res.get('revenue_usd', 0.0):.2f} ({sales_res.get('total_sales_24h', 0)} sales)</p>
      
      <p><strong>2. Today's Product:</strong> {product_res.get('title', 'N/A')}<br/>
      <span style="color: #555;">Status: {product_res.get('status')} | PDF in Repo: <code>{product_res.get('xlsx_file', 'N/A')}</code></span></p>

      <div style="margin: 20px 0;">
        <a href="{live_url}" style="background-color: #111; color: #fff; padding: 12px 20px; text-decoration: none; border-radius: 6px; font-weight: 600; display: inline-block; margin-right: 10px;">
          Review Live Product
        </a>
        <a href="{edit_url}" style="background-color: #f3f4f6; color: #111; padding: 12px 20px; text-decoration: none; border-radius: 6px; font-weight: 600; display: inline-block; border: 1px solid #d1d5db;">
          Edit / Upload File
        </a>
      </div>

      <p><strong>3. Marketing (Dev.to):</strong> {traffic_res.get('title', 'N/A')}<br/>
      <a href="{article_url}" style="color: #2563eb;">Read Published Article &rarr;</a></p>
    </div>
    """

    try:
        res = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {resend_key}", "Content-Type": "application/json"},
            json={
                "from": "CloudPlan CEO <onboarding@resend.dev>",
                "to": [report_to],
                "subject": f"[CloudPlan QA] Review Today's Launch - {product_res.get('title', date_str)}",
                "text": text_body,
                "html": html_body
            },
            timeout=20
        )
        if res.status_code in (200, 201):
            print(f"Daily HTML report sent via Resend to {report_to}.")
        else:
            print(f"[ReporterAgent] Resend error: {res.status_code} {res.text}")
    except Exception as e:
        print(f"[ReporterAgent] Email dispatch failed (non-fatal): {e}")
