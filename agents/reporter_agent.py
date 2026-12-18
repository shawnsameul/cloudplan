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
    body = f"""CLOUDPLAN DAILY CEO BRIEFING ({date_str} UTC)
==================================================

1. REVENUE & SALES (GUMROAD)
- API Status: {sales_res.get('status')}
- Sales (Last 24h): {sales_res.get('total_sales_24h', 0)}
- Revenue (Last 24h): ${sales_res.get('revenue_usd', 0.0):.2f}

2. TRAFFIC & CONTENT AGENT
- Status: {traffic_res.get('status')}
- Article Title: {traffic_res.get('title', 'N/A')}
- Live URL: {traffic_res.get('url', 'Saved in repo output/articles/')}

3. PRODUCT ARCHITECT AGENT
- Status: {product_res.get('status')}
- Asset Generated: {product_res.get('title', 'No new product scheduled today')}
- File Path: {product_res.get('xlsx_file', 'N/A')}

==================================================
Next automated run scheduled in 24 hours via GitHub Actions.
"""
    print(body)

    if not resend_key or not report_to:
        print("RESEND_API_KEY or REPORT_TO_EMAIL missing; skipped email dispatch.")
        return

    try:
        res = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {resend_key}", "Content-Type": "application/json"},
            json={
                "from": "CloudPlan CEO <onboarding@resend.dev>",
                "to": [report_to],
                "subject": f"[CloudPlan CEO] Daily Report - ${sales_res.get('revenue_usd', 0.0):.2f} | {date_str}",
                "text": body
            },
            timeout=20
        )
        if res.status_code in (200, 201):
            print(f"Daily report sent via Resend to {report_to}.")
        else:
            print(f"[ReporterAgent] Resend error: {res.status_code} {res.text}")
    except Exception as e:
        print(f"[ReporterAgent] Email dispatch failed (non-fatal): {e}")
