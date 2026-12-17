import os
import json
import time
from datetime import datetime, timezone
from google import genai
from google.genai import types
import openpyxl
from openpyxl.styles import Font, PatternFill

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
                print(f"[ProductAgent] {model_name} attempt {attempt+1} failed: {e}")
                time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"All models failed. Last error: {last_err}")

def run_product_agent(niche_topic: str, store_url: str) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return {"status": "skipped", "reason": "GEMINI_API_KEY missing"}

    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1"))

    prompt = f"""
    You are an expert B2B Operations Product Architect. Design a high-value Excel template kit for: "{niche_topic}".
    Return ONLY valid JSON with these exact keys:
    {{
        "product_title": "Catchy B2B title",
        "price_usd": 19,
        "gumroad_description": "Persuasive Markdown sales copy for Gumroad highlighting pain points solved and included tabs",
        "sheet_name": "KPI_Tracker",
        "headers": ["Date", "Metric_Name", "Target", "Actual", "Variance_Pct", "Status"],
        "sample_rows": [
            ["2026-12-01", "SLA Adherence", 95, 92, "=(D2-C2)/C2", "Action Needed"],
            ["2026-12-02", "First Call Resolution", 80, 84, "=(D3-C3)/C3", "On Track"]
        ]
    }}
    """

    raw_text = generate_with_fallback(client, prompt)
    spec = json.loads(raw_text)
    os.makedirs("output/products", exist_ok=True)
    slug = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    xlsx_path = f"output/products/kit_{slug}.xlsx"
    md_path = f"output/products/listing_{slug}.md"

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = spec.get("sheet_name", "Dashboard")[:30]

    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    headers = spec.get("headers", [])
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font

    for row in spec.get("sample_rows", []):
        ws.append(row)

    wb.save(xlsx_path)

    with open(md_path, "w", encoding="utf-8") as f:
        f.write(f"# {spec['product_title']} (${spec['price_usd']})\n\n")
        f.write(spec["gumroad_description"])

    return {
        "status": "created",
        "title": spec["product_title"],
        "xlsx_file": xlsx_path,
        "listing_file": md_path
    }
