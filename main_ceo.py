import os
from datetime import datetime, timezone
from agents.product_agent import run_product_agent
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

    # Generate a new Excel product bundle every Monday (weekday == 0) or when forced
    force_product = os.environ.get("FORCE_NEW_PRODUCT", "false").lower() == "true"
    if datetime.now(timezone.utc).weekday() == 0 or force_product:
        product_res = run_product_agent(todays_niche, store_url)
    else:
        product_res = {"status": "standby", "title": "Weekly product cadence (runs Mondays)"}

    traffic_res = run_traffic_agent(todays_niche, store_url)
    sales_res = fetch_gumroad_metrics()
    send_daily_report(product_res, traffic_res, sales_res)

if __name__ == "__main__":
    main()
