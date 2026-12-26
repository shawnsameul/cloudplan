import os
import re
import json
import time
from datetime import datetime, timezone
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
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text, strict=False)
    except json.JSONDecodeError:
        sanitized = re.sub(r'\\(?!["\\/bfnrtu])', r'\\\\', text)
        return json.loads(sanitized, strict=False)

def _archive_article(title: str, body_markdown: str) -> str:
    os.makedirs("output/articles", exist_ok=True)
    date_tag = datetime.now(timezone.utc).strftime("%Y%m%d")
    article_path = f"output/articles/post_{date_tag}.md"
    body = body_markdown.strip()
    content = body if body.startswith("# ") else f"# {title}\n\n{body}\n"
    with open(article_path, "w", encoding="utf-8") as f:
        f.write(content)
    return article_path

def run_traffic_agent(topic: str, store_url: str) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY")
    devto_key = (os.environ.get("DEVTO_API_KEY") or "").strip()

    if not api_key:
        return {"status": "skipped", "title": topic, "reason": "GEMINI_API_KEY missing"}

    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1"))
    prompt = f"""
    Write a practical, SEO-friendly Dev.to article about: "{topic}".
    Include a natural call-to-action at the end inviting readers to explore the full catalog of practical B2B playbooks and operational templates at: {store_url}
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

    article_title = article.get("title", topic)
    article_body = article.get("body_markdown", "")
    article_path = _archive_article(article_title, article_body)

    if not devto_key:
        return {
            "status": "draft_only",
            "title": article_title,
            "url": store_url,
            "article_file": article_path
        }

    try:
        res = requests.post(
            "https://dev.to/api/articles",
            headers={"api-key": devto_key, "Content-Type": "application/json"},
            json={
                "article": {
                    "title": article_title,
                    "published": True,
                    "body_markdown": article_body,
                    "tags": article.get("tags", ["productivity", "ai"])[:4]
                }
            },
            timeout=25
        )
        if res.status_code in (200, 201):
            data = res.json()
            return {
                "status": "published",
                "title": data.get("title", article_title),
                "url": data.get("url", store_url),
                "article_file": article_path
            }
        print(f"[TrafficAgent] Dev.to error {res.status_code}: {res.text[:250]}")
        return {
            "status": f"devto_error_{res.status_code}",
            "title": article_title,
            "url": store_url,
            "article_file": article_path
        }
    except Exception as e:
        return {
            "status": "error_non_fatal",
            "title": article_title,
            "url": store_url,
            "article_file": article_path,
            "reason": str(e)
        }
