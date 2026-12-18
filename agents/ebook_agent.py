import os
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

    # Step 1: Generate ebook blueprint and chapter outline
    outline_prompt = f"""
    Design a practical, high-value B2B operational playbook ebook for: "{niche_topic}".
    Return ONLY valid JSON:
    {{
        "title": "Actionable Ebook Title",
        "subtitle": "Clear outcome-focused subtitle",
        "price_usd": 15,
        "gumroad_description": "Persuasive Markdown sales copy for Gumroad highlighting who this is for, key takeaways, and chapter list",
        "chapters": [
            "Chapter 1: Foundations & Core Metrics",
            "Chapter 2: Step-by-Step Implementation Framework",
            "Chapter 3: Common Operational Pitfalls & Fixes",
            "Chapter 4: Templates, Checklists & Action Plan"
        ]
    }}
    """
    spec = json.loads(generate_with_fallback(client, outline_prompt, "application/json"))

    # Step 2: Generate each chapter sequentially for depth
    chapter_contents = []
    for chapter_title in spec.get("chapters", []):
        ch_prompt = f"""
        Write the full content for "{chapter_title}" of the B2B ebook "{spec['title']}" ({spec['subtitle']}).
        Use clear, direct, practical advice with concrete examples, formulas, and checklists where relevant.
        Output plain text paragraphs separated by blank lines (no Markdown hashtags or bold asterisks). Aim for 600-800 words.
        """
        text = generate_with_fallback(client, ch_prompt, mime_type=None)
        chapter_contents.append((chapter_title, text))

    # Step 3: Compile into a clean PDF
    os.makedirs("output/ebooks", exist_ok=True)
    slug = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    pdf_path = f"output/ebooks/ebook_{slug}.pdf"
    md_path = f"output/ebooks/ebook_listing_{slug}.md"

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

    # Save Gumroad listing copy
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(f"# {spec['title']} (${spec['price_usd']})\n\n")
        f.write(f"*{spec['subtitle']}*\n\n")
        f.write(spec["gumroad_description"])

    return {
        "status": "created",
        "title": spec["title"],
        "pdf_file": pdf_path,
        "listing_file": md_path
    }
