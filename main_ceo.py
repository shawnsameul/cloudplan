import os
import json
import time
from datetime import datetime, timezone
from google import genai
from google.genai import types
from agents.ebook_agent import run_ebook_agent
from agents.visual_agent import generate_cover_and_thumbnail
from agents.gumroad_agent import create_gumroad_draft
from agents.traffic_agent import run_traffic_agent
from agents.reporter_agent import fetch_gumroad_metrics, send_daily_report

HISTORY_FILE = "output/ebook_history.json"
LAST_EBOOK_FILE = "output/last_ebook.json"
DEFAULT_STORE_URL = "https://shawnsamuel.gumroad.com"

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

def load_last_ebook() -> dict:
    if os.path.exists(LAST_EBOOK_FILE):
        with open(LAST_EBOOK_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def save_last_ebook(data: dict):
    os.makedirs("output", exist_ok=True)
    with open(LAST_EBOOK_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

def pick_trending_unique_topic(history: list) -> str:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is missing from environment variables.")

    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1"))

    prompt = f"""
    You are a digital product CEO researching high-demand B2B, AI workflow, career, finance, and operations ebook topics that sell consistently on Gumroad.
    Pick ONE specific, high-demand, evergreen or trending ebook topic for today.

    CRITICAL DEDUPLICATION RULES:
    - Do NOT repeat any exact title below.
    - Do NOT pick a closely overlapping theme (for example, if "lead scoring" or "lead generation" is already listed, do NOT pick another sales lead-gen topic).
    Already-completed topics:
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
    default_store = (os.environ.get("GUMROAD_STORE_URL") or DEFAULT_STORE_URL).strip()
    force_new_ebook = os.environ.get("FORCE_NEW_EBOOK", "false").strip().lower() in ("1", "true", "yes")
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    history = load_history()
    last_ebook = load_last_ebook()

    if not force_new_ebook and last_ebook.get("date") == today_utc and last_ebook.get("product_summary"):
        todays_topic = last_ebook["topic"]
        product_summary = dict(last_ebook["product_summary"])
        product_summary["status"] = f"reused_today | {product_summary.get('status', 'created')}"
        print(f"[MainCEO] FORCE_NEW_EBOOK is false and an ebook was already generated on {today_utc}; reusing '{todays_topic}'.")
    else:
        todays_topic = pick_trending_unique_topic(history)
        print(f"[MainCEO] Today's unique trending topic: {todays_topic}")

        ebook_res = run_ebook_agent(todays_topic, default_store)
        if ebook_res.get("status") != "created":
            print(f"[MainCEO] Ebook creation skipped/failed: {ebook_res}")
            return

        history.append(todays_topic)
        save_history(history)

        visuals = generate_cover_and_thumbnail(
            title=ebook_res["title"],
            subtitle=ebook_res.get("subtitle", todays_topic),
            slug=ebook_res["slug"],
            page_count=ebook_res.get("page_count")
        )

        description_md = ""
        if ebook_res.get("listing_file") and os.path.exists(ebook_res["listing_file"]):
            with open(ebook_res["listing_file"], "r", encoding="utf-8") as f:
                description_md = f.read()

        gumroad_res = create_gumroad_draft(
            title=ebook_res["title"],
            description_md=description_md,
            custom_permalink=ebook_res["slug"],
            price_usd=ebook_res["price_usd"]
        )
        print(f"[MainCEO] Gumroad draft result: {gumroad_res}")

        product_summary = {
            "status": f"{ebook_res['status']} | Gumroad: {gumroad_res.get('status')}",
            "title": ebook_res["title"],
            "price_usd": gumroad_res.get("price_usd", ebook_res["price_usd"]),
            "tags": ebook_res.get("tags", []),
            "short_url": gumroad_res.get("short_url", default_store),
            "edit_url": gumroad_res.get("edit_url", "https://app.gumroad.com/products"),
            "pdf_path": ebook_res.get("pdf_file"),
            "cover_path": visuals.get("cover_path"),
            "thumb_path": visuals.get("thumb_path"),
            "page_count": ebook_res.get("page_count"),
            "chapter_count": ebook_res.get("chapter_count"),
            "table_count": ebook_res.get("table_count"),
            "visual_count": ebook_res.get("visual_count"),
            "word_count": ebook_res.get("word_count"),
        }
        save_last_ebook({
            "date": today_utc,
            "topic": todays_topic,
            "product_summary": product_summary
        })

    # Market the live storefront URL on Dev.to so readers never hit an unpublished draft
    traffic_res = run_traffic_agent(todays_topic, default_store)
    sales_res = fetch_gumroad_metrics()

    send_daily_report(product_summary, traffic_res, sales_res)

if __name__ == "__main__":
    main()
