import os
import json
import time
from datetime import datetime, timezone
from google import genai
from google.genai import types
from agents.ebook_agent import run_ebook_agent
from agents.gumroad_agent import create_gumroad_draft
from agents.traffic_agent import run_traffic_agent
from agents.reporter_agent import fetch_gumroad_metrics, send_daily_report

HISTORY_FILE = "output/ebook_history.json"
MODEL_CHAIN = [
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.8-flash",
    "gemini-3.1-flash-lite"
]

def load_history() -> list:
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return []

def save_history(history: list):
    os.makedirs("output", exist_ok=True)
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2)

def pick_trending_unique_topic(history: list) -> str:
    api_key = os.environ.get("GEMINI_API_KEY")
    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1"))

    prompt = f"""
    You are a digital product CEO researching high-demand B2B, AI workflow, career, finance, and operations ebook topics that sell consistently on Gumroad.
    Pick ONE specific, high-demand, evergreen or trending ebook topic for today.
    CRITICAL: Do NOT repeat or closely overlap with any of these already-completed topics:
    {json.dumps(history)}

    Return ONLY valid JSON:
    {{"topic": "Specific high-demand ebook topic in under 10 words"}}
    """
    for model_name in MODEL_CHAIN:
        for attempt in range(2):
            try:
                res = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(response_mime_type="application/json")
                )
                return json.loads(res.text)["topic"].strip()
            except Exception as e:
                print(f"[MainCEO] Topic pick failed on {model_name}: {e}")
                time.sleep(3 * (attempt + 1))
    raise RuntimeError("Could not generate a unique trending topic.")

def main():
    default_store = os.environ.get("GUMROAD_STORE_URL", "https://shawnsamuel.gumroad.com/l/financialcommand")
    history = load_history()

    # 1. Pick a brand-new high-demand topic (never duplicated)
    todays_topic = pick_trending_unique_topic(history)
    print(f"[MainCEO] Today's unique trending topic: {todays_topic}")

    # 2. Generate the PDF ebook + Gumroad sales listing
    ebook_res = run_ebook_agent(todays_topic, default_store)
    if ebook_res.get("status") != "created":
        print(f"[MainCEO] Ebook creation skipped/failed: {ebook_res}")
        return

    # Save topic permanently to prevent future duplicates
    history.append(todays_topic)
    save_history(history)

    # Read generated listing markdown for Gumroad description
    description = ""
    if ebook_res.get("listing_file") and os.path.exists(ebook_res["listing_file"]):
        with open(ebook_res["listing_file"], "r", encoding="utf-8") as f:
            description = f.read()

    # 3. Create Draft Product on Gumroad (awaiting shareholder approval to attach PDF & publish)
    gumroad_res = create_gumroad_draft(
        title=ebook_res["title"],
        description=description,
        price_usd=15,
        tags=["ebook", "business", "productivity", "guide"]
    )
    print(f"[MainCEO] Gumroad draft result: {gumroad_res}")

    # Use new Gumroad link if created, otherwise fallback to store URL
    marketing_url = gumroad_res.get("short_url") or default_store

    # 4. Market the ebook link for free on Dev.to
    traffic_res = run_traffic_agent(todays_topic, marketing_url)

    # 5. Send Shareholder Approval Briefing via Resend
    sales_res = fetch_gumroad_metrics()
    product_summary = {
        "status": f"{ebook_res['status']} | Gumroad: {gumroad_res.get('status')}",
        "title": f"{ebook_res['title']} (Edit & Attach PDF: {gumroad_res.get('edit_url', 'Check Gumroad')})",
        "xlsx_file": ebook_res.get("pdf_file", "N/A")
    }
    send_daily_report(product_summary, traffic_res, sales_res)

if __name__ == "__main__":
    main()
