import os
import re
import json
import time
from datetime import datetime, timezone
from google import genai
from google.genai import types
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak
from reportlab.lib.colors import HexColor

MODEL_CHAIN = [
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.8-flash",
    "gemini-3.1-flash-lite"
]

def slugify(text: str, max_words: int = 4) -> str:
    clean = re.sub(r"[^a-zA-Z0-9\s-]", "", text).lower().strip()
    words = [w for w in clean.split() if len(w) > 1][:max_words]
    return "-".join(words) if words else f"ebook-{datetime.now(timezone.utc).strftime('%m%d')}"

def clamp_price(raw_price, min_usd: int = 4, max_usd: int = 10) -> int:
    try:
        val = int(round(float(raw_price)))
    except (TypeError, ValueError):
        val = 7
    return max(min_usd, min(max_usd, val))

def generate_with_fallback(client, prompt: str, mime_type: str = "application/json") -> str:
    last_err = None
    for model_name in MODEL_CHAIN:
        for attempt in range(2):
            try:
                config = types.GenerateContentConfig(response_mime_type=mime_type) if mime_type else None
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=config
                )
                return response.text
            except Exception as e:
                last_err = e
                print(f"[EbookAgent] {model_name} attempt {attempt+1} failed: {e}")
                time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"All models failed. Last error: {last_err}")

def run_ebook_agent(niche_topic: str, store_url: str) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return {"status": "skipped", "reason": "GEMINI_API_KEY missing"}

    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1"))

    outline_prompt = f"""
    Design a practical, high-value B2B operational playbook ebook for: "{niche_topic}".
    Return ONLY valid JSON:
    {{
        "title": "Clear, punchy ebook title (5-8 words)",
        "subtitle": "Outcome-focused subtitle",
        "url_slug": "short-meaningful-slug-no-numbers",
        "price_usd": 7,
        "gumroad_description": "Clean Markdown sales copy with an opening hook, ### What You Will Learn bullet list, ### Who This Is For bullet list, and ### What Is Included section.",
        "chapters": [
            "Chapter 1: Foundations & Core Metrics",
            "Chapter 2: Step-by-Step Implementation Framework",
            "Chapter 3: Common Operational Pitfalls & Fixes",
            "Chapter 4: Templates, Checklists & Action Plan"
        ]
    }}
    IMPORTANT:
    - price_usd MUST be an integer between 4 and 10 inclusive.
    - url_slug MUST be lowercase letters and hyphens only (2-4 words, meaningful to the product, NO random codes or dates).
    """
    spec = json.loads(generate_with_fallback(client, outline_prompt, "application/json"))

    price_usd = clamp_price(spec.get("price_usd", 7), 4, 10)
    custom_slug = slugify(spec.get("url_slug") or spec["title"])

    chapter_contents = []
    for chapter_title in spec.get("chapters", []):
        ch_prompt = f"""
        Write the full content for "{chapter_title}" of the B2B ebook "{spec['title']}" ({spec['subtitle']}).
        Use clear, direct, practical advice with concrete examples, formulas, and checklists where relevant.
        Output plain text paragraphs separated by blank lines (no Markdown hashtags or bold asterisks). Aim for 600-800 words.
        """
        text = generate_with_fallback(client, ch_prompt, mime_type=None)
        chapter_contents.append((chapter_title, text))

    os.makedirs("output/ebooks", exist_ok=True)
    pdf_path = f"output/ebooks/{custom_slug}.pdf"
    md_path = f"output/ebooks/{custom_slug}_listing.md"

    doc = SimpleDocTemplate(pdf_path, pagesize=LETTER, rightMargin=54, leftMargin=54, topMargin=54, bottomMargin=54)
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle("BookTitle", parent=styles["Title"], fontSize=24, spaceAfter=14, textColor=HexColor("#1F4E78"))
    subtitle_style = ParagraphStyle("BookSub", parent=styles["Heading2"], fontSize=14, spaceAfter=30, textColor=HexColor("#4F81BD"))
    chapter_style = ParagraphStyle("Chapter", parent=styles["Heading1"], fontSize=16, spaceBefore=10, spaceAfter=12, textColor=HexColor("#1F4E78"))
    body_style = ParagraphStyle("Body", parent=styles["Normal"], fontSize=10.5, leading=15, spaceAfter=10)

    story = [
        Spacer(1, 140),
        Paragraph(spec["title"], title_style),
        Paragraph(spec["subtitle"], subtitle_style),
        Paragraph(f"Published by CloudPlan Ops | {store_url}", body_style),
        PageBreak()
    ]

    for ch_title, ch_text in chapter_contents:
        story.append(Paragraph(ch_title, chapter_style))
        for para in ch_text.split("\n\n"):
            cleaned = para.strip().replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            if cleaned:
                story.append(Paragraph(cleaned, body_style))
        story.append(PageBreak())

    doc.build(story)

    with open(md_path, "w", encoding="utf-8") as f:
        f.write(spec["gumroad_description"])

    return {
        "status": "created",
        "title": spec["title"],
        "subtitle": spec["subtitle"],
        "slug": custom_slug,
        "price_usd": price_usd,
        "pdf_file": pdf_path,
        "listing_file": md_path
    }
