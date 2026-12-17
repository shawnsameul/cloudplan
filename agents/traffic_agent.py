import os
import json
import time
import requests
from datetime import datetime, timezone
from google import genai
from google.genai import types

MODEL_CHAIN = [
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.8-flash",
    "gemini-3.1-flash-lite"
]

def generate_with_fallback(client, prompt: str) -> str:
    last_err = None
    for model_name in MODEL_CHAIN:
        for attempt in range(2):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(response_mime_type="application/json")
                )
                return response.text
            except Exception as e:
                last_err = e
                print(f"[TrafficAgent] {model_name} attempt {attempt+1} failed: {e}")
                time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"All models failed. Last error: {last_err}")

def run_traffic_agent(niche_topic: str, store_url: str) -> dict:
    gemini_key = os.environ.get("GEMINI_API_KEY")
    devto_key = os.environ.get("DEVTO_API_KEY")

    if not gemini_key:
        return {"status": "skipped", "reason": "GEMINI_API_KEY missing"}

    client = genai.Client(api_key=gemini_key, http_options=types.HttpOptions(api_version="v1"))

    prompt = f"""
    Write an actionable, SEO-optimized B2B operations guide related to: "{niche_topic}".
    Include real formulas/SOP frameworks readers can use immediately, and naturally recommend downloading the full automated Excel & SOP bundle at {store_url}.
    Return ONLY valid JSON:
    {{
        "title": "SEO-friendly title under 65 characters",
        "tags": ["productivity", "management", "excel", "operations"],
        "body_markdown": "Full 700-word practical guide in Markdown"
    }}
    """

    raw_text = generate_with_fallback(client, prompt)
    article = json.loads(raw_text)
    os.makedirs("output/articles", exist_ok=True)
    slug = datetime.now(timezone.utc).strftime("%Y%m%d")
    with open(f"output/articles/post_{slug}.md", "w", encoding="utf-8") as f:
        f.write(f"# {article['title']}\n\n{article['body_markdown']}")

    if not devto_key:
        return {"status": "draft_saved_only", "title": article["title"], "reason": "DEVTO_API_KEY not set"}

    res = requests.post(
        "https://dev.to/api/articles",
        headers={"api-key": devto_key, "Content-Type": "application/json"},
        json={
            "article": {
                "title": article["title"],
                "published": True,
                "body_markdown": article["body_markdown"],
                "tags": article.get("tags", ["productivity", "operations"])[:4]
            }
        },
        timeout=30
    )

    if res.status_code in (200, 201):
        return {"status": "published", "url": res.json().get("url"), "title": article["title"]}
    return {"status": "publish_failed", "code": res.status_code, "error": res.text[:200]}
