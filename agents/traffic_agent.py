import os
import re
import json
import time
import requests
from google import genai
from google.genai import types

MODEL_CHAIN = [
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.8-flash",
    "gemini-3.1-flash-lite"
]

def _safe_parse_json(raw_text: str) -> dict:
    text = raw_text.strip()
    # Strip markdown code fences if present
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text, strict=False)
    except json.JSONDecodeError:
        # Escape stray backslashes that aren't valid JSON escape sequences
        sanitized = re.sub(r'\\(?!["\\/bfnrtu])', r'\\\\', text)
        return json.loads(sanitized, strict=False)

def run_traffic_agent(topic: str, store_url: str) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY")
    devto_key = (os.environ.get("DEVTO_API_KEY") or "").strip()

    if not api_key:
        return {"status": "skipped", "title": topic, "reason": "GEMINI_API_KEY missing"}

    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1"))
    prompt = f"""
    Write a practical, SEO-friendly Dev.to article about: "{topic}".
    Include a natural call-to-action at the end linking to: {store_url}
    Return ONLY valid JSON:
    {{
        "title": "Engaging article title",
        "tags": ["productivity", "ai", "automation", "business"],
        "body_markdown": "Full article in clean Markdown (do NOT use stray backslashes or raw regex)."
    }}
    """

    article = None
    last_err = None
    for model_name in MODEL_CHAIN:
        for attempt in range(2):
            try:
                res = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(response_mime_type="application/json")
                )
                article = _safe_parse_json(res.text)
                break
            except Exception as e:
                last_err = e
                print(f"[TrafficAgent] {model_name} attempt {attempt+1} failed: {e}")
                time.sleep(2 * (attempt + 1))
        if article:
            break

    if not article:
        return {
            "status": "error_non_fatal",
            "title": topic,
            "url": store_url,
            "reason": str(last_err)
        }

    if not devto_key:
        return {"status": "draft_only", "title": article.get("title", topic), "url": store_url}

    try:
        res = requests.post(
            "[https://dev.to/api/articles](https://dev.to/api/articles)",
            headers={"api-key": devto_key, "Content-Type": "application/json"},
            json={
                "article": {
                    "title": article.get("title", topic),
                    "published": True,
                    "body_markdown": article.get("body_markdown", ""),
                    "tags": article.get("tags", ["productivity", "ai"])[:4]
                }
            },
            timeout=25
        )
        if res.status_code in (200, 201):
            data = res.json()
            return {
                "status": "published",
                "title": data.get("title", article.get("title")),
                "url": data.get("url", store_url)
            }
        return {"status": f"devto_error_{res.status_code}", "title": article.get("title", topic), "url": store_url}
    except Exception as e:
        return {"status": "error_non_fatal", "title": article.get("title", topic), "url": store_url, "reason": str(e)}
