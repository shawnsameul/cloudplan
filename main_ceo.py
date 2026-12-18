import os
from datetime import datetime, timezone
from agents.product_agent import run_product_agent
from agents.ebook_agent import run_ebook_agent
from agents.traffic_agent import run_traffic_agent
from agents.reporter_agent import fetch_gumroad_metrics, send_daily_report

NICHES = [
    "Call Center & BPO Shrinkage, AHT, and SLA Forecasting",
    "Small Agency Client Retainer & Profit Margin Tracking",
    "Freelancer Invoice, Expense & Tax Reconciliation",
    "Remote Team SOP Onboarding & KPI Scorecard",
    "E-commerce Inventory Reorder & COGS Calculator",
    "SaaS Customer Churn & Retention Cohort Tracker",
    "Collections & Accounts Receivable Aging & PTP Tracker"
]

def main():
    store_url = os.environ.get("GUMROAD_STORE_URL", "https://gumroad.com")
    day_of_year = datetime.now(timezone.utc).timetuple().tm_yday
    todays_niche = NICHES[day_of_year % len(NICHES)]
    weekday = datetime.now(timezone.utc).weekday()

    force_product = os.environ.get("FORCE_NEW_PRODUCT", "false").lower() == "true"
    force_ebook = os.environ.get("FORCE_NEW_EBOOK", "false").lower() == "true"

    # Excel product on Mondays (weekday 0)
    if weekday == 0 or force_product:
        product_res = run_product_agent(todays_niche, store_url)
    else:
        product_res = {"status": "standby", "title": "Weekly Excel cadence (runs Mondays)"}

    # PDF ebook on Thursdays (weekday 3)
    if weekday == 3 or force_ebook:
        ebook_res = run_ebook_agent(todays_niche, store_url)
        print(f"[MainCEO] Ebook Agent result: {ebook_res}")
    else:
        ebook_res = {"status": "standby", "title": "Weekly Ebook cadence (runs Thursdays)"}

    traffic_res = run_traffic_agent(todays_niche, store_url)
    sales_res = fetch_gumroad_metrics()
    send_daily_report(product_res, traffic_res, sales_res)

if __name__ == "__main__":
    main()
