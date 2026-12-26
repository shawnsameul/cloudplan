import os
import re
import json
import time
import tempfile
from datetime import datetime, timezone
from google import genai
from google.genai import types
from PIL import Image as PILImage
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.units import inch
from reportlab.lib.colors import HexColor
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import (
    BaseDocTemplate,
    PageTemplate,
    Frame,
    Paragraph,
    Spacer,
    PageBreak,
    Table,
    TableStyle,
    Image,
    KeepTogether,
    NextPageTemplate,
)
from reportlab.platypus.tableofcontents import TableOfContents
from agents.visual_agent import generate_pdf_cover, generate_chapter_visual

MODEL_CHAIN = [
    "gemini-3.5-flash-lite",
    "gemini-3.6-flash",
    "gemini-3.8-flash",
    "gemini-3.1-flash-lite"
]

# Design tokens
HEX_NAVY = "#0F2942"
HEX_NAVY_MID = "#1B4368"
HEX_SLATE_BLUE = "#2B6CB0"
HEX_EMERALD = "#10B981"
HEX_EMERALD_DARK = "#059669"
HEX_AMBER = "#D97706"
HEX_TEXT = "#1E293B"
HEX_MUTED = "#64748B"
HEX_BORDER = "#CBD5E1"
HEX_ZEBRA = "#F1F5F9"
HEX_ICE = "#F0F5FA"
HEX_MINT_BG = "#ECFDF5"
HEX_AMBER_BG = "#FFFBEB"

PAGE_W, PAGE_H = LETTER  # 612 x 792 pt
MARGIN_X = 46
MARGIN_TOP = 50
MARGIN_BOT = 48
CONTENT_W = PAGE_W - (2 * MARGIN_X)  # 520 pt
CONTENT_H = PAGE_H - MARGIN_TOP - MARGIN_BOT  # 694 pt

VISUAL_TYPES_ROTATION = ["process", "bar", "line", "barh", "matrix", "funnel", "bar", "process"]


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


def _normalize_gumroad_tags(raw_tags, fallback_topic: str = "", limit: int = 5) -> list:
    candidates = []
    if isinstance(raw_tags, str):
        candidates = [t.strip() for t in raw_tags.split(",")]
    elif isinstance(raw_tags, (list, tuple)):
        candidates = [str(t).strip() for t in raw_tags]

    cleaned = []
    seen = set()
    for tag in candidates:
        t = re.sub(r"^#+", "", tag).strip().lower()
        t = re.sub(r"\s+", " ", t)
        t = re.sub(r"[^a-z0-9\s-]", "", t).strip()
        if t and t not in seen:
            seen.add(t)
            cleaned.append(t[:32])
        if len(cleaned) >= limit:
            break

    if not cleaned:
        fallback_words = [w for w in slugify(fallback_topic, max_words=3).split("-") if w]
        defaults = [
            " ".join(fallback_words[:2]) if fallback_words else "b2b",
            "ai automation",
            "productivity",
            "playbook",
            "business",
        ]
        for d in defaults:
            if d not in seen:
                seen.add(d)
                cleaned.append(d)
            if len(cleaned) >= limit:
                break

    return cleaned[:limit]


def _safe_parse_json(raw_text: str) -> dict:
    text = (raw_text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    # Locate outer JSON object if extra commentary slipped in
    if not text.startswith("{"):
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if match:
            text = match.group(0)
    try:
        return json.loads(text, strict=False)
    except json.JSONDecodeError:
        sanitized = re.sub(r'\\(?!["\\/bfnrtu])', r'\\\\', text)
        return json.loads(sanitized, strict=False)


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


def _generate_json_with_fallback(client, prompt: str, max_parse_retries: int = 2) -> dict:
    last_err = None
    for _ in range(max_parse_retries):
        raw = generate_with_fallback(client, prompt, mime_type="application/json")
        try:
            data = _safe_parse_json(raw)
            if isinstance(data, dict):
                return data
            last_err = ValueError("Response JSON was not an object")
        except Exception as e:
            last_err = e
            print(f"[EbookAgent] JSON parse failed, retrying generation: {e}")
            time.sleep(2)
    raise RuntimeError(f"Failed to parse valid JSON object after retries: {last_err}")


def _format_rich_text(text: str) -> str:
    if text is None:
        return ""
    s = str(text).strip()
    s = re.sub(r"^#{1,6}\s+", "", s)
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<i>\1</i>", s)
    s = re.sub(r"`([^`]+)`", r'<font name="Courier" color="#0F2942">\1</font>', s)
    s = s.replace("\n", "<br/>")
    return s


def _safe_para(text: str, style: ParagraphStyle) -> Paragraph:
    try:
        return Paragraph(_format_rich_text(text), style)
    except Exception:
        plain = str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        return Paragraph(plain, style)


def _scaled_image(path: str, max_w: float, max_h: float) -> Image:
    with PILImage.open(path) as im:
        iw, ih = im.size
    ratio = min(max_w / max(1, iw), max_h / max(1, ih))
    return Image(path, width=iw * ratio, height=ih * ratio)


def _build_styles() -> dict:
    base = getSampleStyleSheet()
    return {
        "kicker": ParagraphStyle(
            "Kicker", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=8.5, leading=11, textColor=HexColor(HEX_EMERALD_DARK),
            spaceAfter=4, alignment=TA_LEFT
        ),
        "front_title": ParagraphStyle(
            "FrontTitle", parent=base["Title"], fontName="Helvetica-Bold",
            fontSize=21, leading=26, textColor=HexColor(HEX_NAVY),
            spaceAfter=8, alignment=TA_LEFT
        ),
        "front_sub": ParagraphStyle(
            "FrontSub", parent=base["Normal"], fontName="Helvetica",
            fontSize=10.5, leading=15, textColor=HexColor(HEX_MUTED),
            spaceAfter=12
        ),
        "ch_label": ParagraphStyle(
            "ChLabel", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=8.5, leading=11, textColor=HexColor("#6EE7B7"), spaceAfter=3
        ),
        "ch_title": ParagraphStyle(
            "ChTitle", parent=base["Heading1"], fontName="Helvetica-Bold",
            fontSize=17, leading=21, textColor=HexColor("#FFFFFF"), spaceAfter=4
        ),
        "ch_hook": ParagraphStyle(
            "ChHook", parent=base["Normal"], fontName="Helvetica-Oblique",
            fontSize=9.3, leading=13, textColor=HexColor("#DCE8F4"), spaceAfter=0
        ),
        "h2": ParagraphStyle(
            "H2", parent=base["Heading2"], fontName="Helvetica-Bold",
            fontSize=12.2, leading=15.5, textColor=HexColor(HEX_NAVY),
            spaceBefore=11, spaceAfter=5
        ),
        "body": ParagraphStyle(
            "Body", parent=base["Normal"], fontName="Helvetica",
            fontSize=9.3, leading=13.5, textColor=HexColor(HEX_TEXT),
            spaceAfter=6.5, alignment=TA_LEFT
        ),
        "bullet": ParagraphStyle(
            "Bullet", parent=base["Normal"], fontName="Helvetica",
            fontSize=9.0, leading=12.8, textColor=HexColor(HEX_TEXT),
            leftIndent=14, firstLineIndent=-9, spaceAfter=3.8
        ),
        "takeaway_title": ParagraphStyle(
            "TakeawayTitle", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=9.0, leading=11.5, textColor=HexColor(HEX_EMERALD_DARK), spaceAfter=4
        ),
        "takeaway_item": ParagraphStyle(
            "TakeawayItem", parent=base["Normal"], fontName="Helvetica",
            fontSize=8.9, leading=12.5, textColor=HexColor(HEX_TEXT),
            leftIndent=12, firstLineIndent=-8, spaceAfter=2.5
        ),
        "callout_title": ParagraphStyle(
            "CalloutTitle", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=8.8, leading=11.5, textColor=HexColor(HEX_NAVY), spaceAfter=3
        ),
        "callout_body": ParagraphStyle(
            "CalloutBody", parent=base["Normal"], fontName="Helvetica",
            fontSize=8.8, leading=12.6, textColor=HexColor(HEX_TEXT), spaceAfter=0
        ),
        "caption": ParagraphStyle(
            "Caption", parent=base["Normal"], fontName="Helvetica-Oblique",
            fontSize=7.9, leading=10.5, textColor=HexColor(HEX_MUTED),
            alignment=TA_CENTER, spaceBefore=3, spaceAfter=8
        ),
        "table_title": ParagraphStyle(
            "TableTitle", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=9.0, leading=12, textColor=HexColor(HEX_NAVY),
            spaceBefore=7, spaceAfter=3
        ),
        "th": ParagraphStyle(
            "TH", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=8.1, leading=10.5, textColor=HexColor("#FFFFFF")
        ),
        "td": ParagraphStyle(
            "TD", parent=base["Normal"], fontName="Helvetica",
            fontSize=7.9, leading=10.8, textColor=HexColor(HEX_TEXT)
        ),
        "check": ParagraphStyle(
            "Check", parent=base["Normal"], fontName="Helvetica",
            fontSize=8.9, leading=12.6, textColor=HexColor(HEX_TEXT),
            leftIndent=0, firstLineIndent=0, spaceAfter=0
        ),
        "kpi_val": ParagraphStyle(
            "KpiVal", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=14, leading=17, textColor=HexColor(HEX_NAVY), alignment=TA_CENTER
        ),
        "kpi_lbl": ParagraphStyle(
            "KpiLbl", parent=base["Normal"], fontName="Helvetica",
            fontSize=7.8, leading=10, textColor=HexColor(HEX_MUTED), alignment=TA_CENTER
        ),
        "toc_h": ParagraphStyle(
            "TocH", parent=base["Normal"], fontName="Helvetica-Bold",
            fontSize=9.6, leading=15, textColor=HexColor(HEX_NAVY), spaceBefore=4, spaceAfter=2
        ),
        "cta_center": ParagraphStyle(
            "CtaCenter", parent=base["Normal"], fontName="Helvetica",
            fontSize=10, leading=14.5, textColor=HexColor(HEX_TEXT),
            alignment=TA_CENTER, spaceAfter=8
        ),
    }


def _make_callout_box(title: str, body: str, styles: dict, kind: str = "tip") -> Table:
    kind_l = (kind or "tip").lower()
    if kind_l in ("warning", "pitfall", "mistake"):
        accent, bg, label_prefix = HEX_AMBER, HEX_AMBER_BG, "WATCH OUT"
    elif kind_l in ("case_study", "example", "scenario"):
        accent, bg, label_prefix = HEX_SLATE_BLUE, HEX_ICE, "REAL-WORLD SCENARIO"
    elif kind_l in ("formula", "framework", "template"):
        accent, bg, label_prefix = HEX_NAVY, HEX_ICE, "FRAMEWORK / FORMULA"
    elif kind_l in ("quick_win", "action"):
        accent, bg, label_prefix = HEX_EMERALD_DARK, HEX_MINT_BG, "15-MINUTE QUICK WIN"
    else:
        accent, bg, label_prefix = HEX_EMERALD, HEX_MINT_BG, "PRO TIP"

    display_title = f"{label_prefix}  •  {title}" if title else label_prefix
    t_style = ParagraphStyle("CT_" + kind_l, parent=styles["callout_title"], textColor=HexColor(accent))
    content = [_safe_para(display_title, t_style), _safe_para(body, styles["callout_body"])]
    tbl = Table([[content]], colWidths=[CONTENT_W])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), HexColor(bg)),
        ("LINEBEFORE", (0, 0), (0, -1), 4, HexColor(accent)),
        ("BOX", (0, 0), (-1, -1), 0.4, HexColor("#DCE4EE")),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return tbl


def _make_takeaways_box(items: list, styles: dict) -> Table:
    rows = [_safe_para("CHAPTER KEY TAKEAWAYS", styles["takeaway_title"])]
    for it in (items or [])[:5]:
        rows.append(_safe_para(f"• {it}", styles["takeaway_item"]))
    tbl = Table([[rows]], colWidths=[CONTENT_W])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), HexColor(HEX_MINT_BG)),
        ("LINEBEFORE", (0, 0), (0, -1), 4, HexColor(HEX_EMERALD)),
        ("BOX", (0, 0), (-1, -1), 0.5, HexColor("#BBF7D0")),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return tbl


def _make_chapter_banner(label: str, title: str, hook: str, styles: dict, toc_key: str) -> Table:
    content = [
        _safe_para(label.upper(), styles["ch_label"]),
        _safe_para(title, styles["ch_title"]),
    ]
    if hook:
        content.append(_safe_para(hook, styles["ch_hook"]))
    tbl = Table([[content]], colWidths=[CONTENT_W])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), HexColor(HEX_NAVY)),
        ("LINEBELOW", (0, 0), (-1, -1), 3.5, HexColor(HEX_EMERALD)),
        ("LEFTPADDING", (0, 0), (-1, -1), 16),
        ("RIGHTPADDING", (0, 0), (-1, -1), 16),
        ("TOPPADDING", (0, 0), (-1, -1), 14),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 14),
    ]))
    tbl._toc_level = 0
    tbl._toc_text = f"{label}: {title}"
    tbl._bookmark_key = toc_key
    return tbl


def _make_styled_table(headers: list, rows: list, styles: dict, col_ratios: list | None = None) -> Table | None:
    if not headers or not rows:
        return None
    ncols = len(headers)
    norm_rows = []
    for r in rows:
        row_vals = list(r) if isinstance(r, (list, tuple)) else [str(r)]
        if len(row_vals) < ncols:
            row_vals += [""] * (ncols - len(row_vals))
        norm_rows.append(row_vals[:ncols])

    if col_ratios and len(col_ratios) == ncols and sum(col_ratios) > 0:
        s = sum(col_ratios)
        col_widths = [(float(c) / s) * CONTENT_W for c in col_ratios]
    else:
        # Auto-weight slightly wider columns for columns with longer sample text
        weights = []
        for ci in range(ncols):
            avg_len = max(len(str(headers[ci])), sum(len(str(r[ci])) for r in norm_rows) / max(1, len(norm_rows)))
            weights.append(max(12.0, min(65.0, avg_len)))
        total_w = sum(weights)
        col_widths = [(w / total_w) * CONTENT_W for w in weights]

    data = [[_safe_para(h, styles["th"]) for h in headers]]
    for r in norm_rows:
        data.append([_safe_para(c, styles["td"]) for c in r])

    tbl = Table(data, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), HexColor(HEX_NAVY)),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [HexColor("#FFFFFF"), HexColor(HEX_ZEBRA)]),
        ("LINEBELOW", (0, 0), (-1, 0), 1.6, HexColor(HEX_EMERALD)),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, HexColor(HEX_BORDER)),
        ("BOX", (0, 0), (-1, -1), 0.5, HexColor(HEX_BORDER)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 5.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5.5),
    ]))
    return tbl


def _make_kpi_strip(kpis: list, styles: dict) -> Table:
    cards = (kpis or [])[:3]
    while len(cards) < 3:
        cards.append({"value": "100%", "label": "Actionable"})
    col_w = CONTENT_W / 3.0
    cells = []
    for k in cards:
        val = str(k.get("value", ""))
        lbl = str(k.get("label", ""))
        cells.append([_safe_para(val, styles["kpi_val"]), _safe_para(lbl, styles["kpi_lbl"])])
    tbl = Table([cells], colWidths=[col_w] * 3)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), HexColor(HEX_ICE)),
        ("LINEABOVE", (0, 0), (-1, -1), 2.5, HexColor(HEX_EMERALD)),
        ("BOX", (0, 0), (-1, -1), 0.5, HexColor(HEX_BORDER)),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, HexColor(HEX_BORDER)),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]))
    return tbl


class EbookDocTemplate(BaseDocTemplate):
    def afterFlowable(self, flowable):
        if hasattr(flowable, "_toc_level") and hasattr(flowable, "_toc_text"):
            level = flowable._toc_level
            plain_text = str(flowable._toc_text)
            xml_text = plain_text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            key = getattr(flowable, "_bookmark_key", None)
            if key:
                try:
                    self.canv.bookmarkPage(key)
                    self.canv.addOutlineEntry(plain_text, key, level=level, closed=False)
                except Exception:
                    pass
            self.notify("TOCEntry", (level, xml_text, self.page, key))


class NumberedCanvas(pdfcanvas.Canvas):
    def __init__(self, *args, book_title: str = "CloudPlan Ops Playbook", **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []
        self._book_title = book_title

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_chrome(num_pages)
            super().showPage()
        super().save()

    def _draw_chrome(self, total_pages: int):
        # Leave page 1 (full-bleed cover) clean
        if self._pageNumber <= 1:
            return
        self.saveState()
        # Running header
        self.setStrokeColor(HexColor(HEX_BORDER))
        self.setLineWidth(0.5)
        self.line(MARGIN_X, PAGE_H - 34, PAGE_W - MARGIN_X, PAGE_H - 34)
        self.setFont("Helvetica-Bold", 7.2)
        self.setFillColor(HexColor(HEX_EMERALD_DARK))
        self.drawString(MARGIN_X, PAGE_H - 28, "CLOUDPLAN OPS")
        self.setFont("Helvetica", 7.2)
        self.setFillColor(HexColor(HEX_MUTED))
        short_title = (self._book_title[:68] + "…") if len(self._book_title) > 70 else self._book_title
        self.drawRightString(PAGE_W - MARGIN_X, PAGE_H - 28, short_title)

        # Running footer
        self.line(MARGIN_X, 34, PAGE_W - MARGIN_X, 34)
        self.setFont("Helvetica", 7.2)
        self.setFillColor(HexColor(HEX_MUTED))
        self.drawString(MARGIN_X, 22, "Practical B2B Playbook Series")
        self.setFont("Helvetica-Bold", 7.4)
        self.setFillColor(HexColor(HEX_NAVY))
        self.drawRightString(PAGE_W - MARGIN_X, 22, f"Page {self._pageNumber} of {total_pages}")
        self.restoreState()


def _count_words_in_chapters(chapters: list, bonus: dict) -> int:
    chunks = []
    for ch in chapters:
        chunks.append(str(ch.get("hook", "")))
        chunks.extend(str(x) for x in ch.get("key_takeaways", []))
        for sec in ch.get("sections", []):
            chunks.append(str(sec.get("heading", "")))
            chunks.extend(str(p) for p in sec.get("paragraphs", []))
            chunks.extend(str(b) for b in sec.get("bullets", []))
            co = sec.get("callout") or {}
            if isinstance(co, dict):
                chunks.append(str(co.get("body", "")))
        chunks.extend(str(c) for c in ch.get("checklist", []))
        qw = ch.get("quick_win") or {}
        if isinstance(qw, dict):
            chunks.append(str(qw.get("body", "")))
    if isinstance(bonus, dict):
        chunks.append(str(bonus.get("intro", "")))
        for r in bonus.get("prompt_library", {}).get("rows", []):
            chunks.extend(str(x) for x in r)
        for r in bonus.get("roadmap_table", {}).get("rows", []):
            chunks.extend(str(x) for x in r)
    return sum(len(c.split()) for c in chunks)


def _generate_chapter(client, spec: dict, ch_index: int, ch_info: dict, visual_type: str) -> dict:
    ch_num = f"{ch_index:02d}"
    ch_title = ch_info["title"]
    ch_focus = ch_info.get("focus", "")

    visual_schema_hint = {
        "process": '{"type": "process", "title": "...", "subtitle": "...", "steps": [{"title": "Short step", "detail": "Concise action (6-10 words)"}]} (4 or 5 steps)',
        "bar": '{"type": "bar", "title": "...", "subtitle": "...", "y_label": "...", "unit": "%", "primary_name": "After / Best-in-Class", "secondary_name": "Before / Typical", "labels": ["...", "..."], "values": [72, 85], "secondary_values": [38, 49]} (4-6 labels)',
        "barh": '{"type": "barh", "title": "...", "subtitle": "...", "x_label": "...", "unit": "%", "labels": ["...", "..."], "values": [88, 74, 62, 51, 39]} (4-6 labels)',
        "line": '{"type": "line", "title": "...", "subtitle": "...", "y_label": "...", "unit": "%", "primary_name": "With System", "secondary_name": "Manual Baseline", "labels": ["M1", "M2", "M3", "M4", "M5", "M6"], "values": [18, 32, 48, 63, 78, 90], "secondary_values": [15, 18, 21, 23, 25, 27]}',
        "matrix": '{"type": "matrix", "title": "...", "subtitle": "...", "x_label": "Implementation Effort (Low to High)", "y_label": "Business Impact (Low to High)", "points": [{"label": "Action name", "x": 25, "y": 82}]} (5-6 points, x & y between 12 and 88)',
        "funnel": '{"type": "funnel", "title": "...", "subtitle": "...", "unit": "%", "labels": ["Stage 1", "Stage 2", "Stage 3", "Stage 4", "Stage 5"], "values": [100, 72, 50, 32, 18]}'
    }[visual_type]

    prompt = f"""
    You are a bestselling B2B author writing like Harvard Business Review meets an actionable field manual.
    Write Chapter {ch_index} of the ebook: "{spec['title']}" — "{spec['subtitle']}".
    Chapter Title: "{ch_title}"
    Chapter Focus: {ch_focus}

    QUALITY BAR (CRITICAL):
    - Engaging, sharp, practical voice — use concrete numbers, realistic mini-scenarios, crisp frameworks, and zero fluff.
    - Every paragraph must deliver real operational value (no generic filler like "In today's fast-paced world...").
    - Target 900 to 1,050 words total across the 3 sections, bullets, callouts, and worked example.
    - Use **bold** sparingly inside paragraphs for key terms or punchlines. Do NOT use markdown hashtags (#).
    - Provide realistic, illustrative benchmark figures in charts/tables (label chart subtitle with "Illustrative benchmark" or similar when not citing a named external study).

    Return ONLY valid JSON with this exact structure:
    {{
      "chapter_label": "CHAPTER {ch_num}",
      "title": "{ch_title}",
      "hook": "1 punchy italic opening sentence or provocative question (under 24 words)",
      "key_takeaways": [
        "Takeaway 1 (concrete, under 20 words)",
        "Takeaway 2",
        "Takeaway 3",
        "Takeaway 4"
      ],
      "sections": [
        {{
          "heading": "Section 1 engaging title",
          "paragraphs": ["Paragraph 1 (80-110 words)", "Paragraph 2 (80-110 words)"],
          "bullets": ["**Term:** Crisp tactical point", "**Term:** Crisp tactical point", "**Term:** Crisp tactical point"],
          "callout": {{"kind": "case_study", "title": "Short title", "body": "Concrete 2-3 sentence real-world scenario with numbers showing before & after."}}
        }},
        {{
          "heading": "Section 2 engaging title",
          "paragraphs": ["Paragraph 1 (80-110 words)", "Paragraph 2 (80-110 words)"],
          "bullets": ["**Step 1:** ...", "**Step 2:** ...", "**Step 3:** ..."],
          "callout": {{"kind": "formula", "title": "Short formula or rule title", "body": "Exact formula, decision rule, or scoring model with a quick worked example."}}
        }},
        {{
          "heading": "Section 3 engaging title",
          "paragraphs": ["Paragraph 1 (80-110 words)", "Paragraph 2 (80-110 words)"],
          "bullets": ["**Pitfall:** Fix", "**Pitfall:** Fix", "**Pitfall:** Fix"],
          "callout": {{"kind": "warning", "title": "Common Mistake to Avoid", "body": "Specific failure mode and how to prevent it."}}
        }}
      ],
      "table": {{
        "title": "Table {ch_index}.1: Descriptive framework or comparison table title",
        "headers": ["Column 1", "Column 2", "Column 3", "Column 4"],
        "rows": [
          ["Row 1 Col 1", "...", "...", "..."],
          ["Row 2 Col 1", "...", "...", "..."],
          ["Row 3 Col 1", "...", "...", "..."],
          ["Row 4 Col 1", "...", "...", "..."],
          ["Row 5 Col 1", "...", "...", "..."]
        ]
      }},
      "visual": {visual_schema_hint},
      "checklist": [
        "Actionable step 1 someone can verify today",
        "Actionable step 2",
        "Actionable step 3",
        "Actionable step 4",
        "Actionable step 5"
      ],
      "quick_win": {{
        "title": "Short quick-win title",
        "body": "Exact 15-minute exercise a reader can complete right now with immediate payoff."
      }}
    }}
    """
    return _generate_json_with_fallback(client, prompt)


def run_ebook_agent(niche_topic: str, store_url: str) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return {"status": "skipped", "reason": "GEMINI_API_KEY missing"}

    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1"))

    # Step 1: Master 8-chapter Blueprint
    outline_prompt = f"""
    You are a top-tier B2B publishing director designing a premium, illustrated 20-30 page operational playbook PDF on: "{niche_topic}".
    Return ONLY valid JSON:
    {{
        "title": "Clear, punchy, outcome-driven title (5-8 words)",
        "subtitle": "Concrete outcome-focused subtitle (10-16 words)",
        "tagline": "SHORT CATEGORY BADGE (3-5 words, uppercase)",
        "url_slug": "short-meaningful-slug-no-numbers",
        "price_usd": 9,
        "gumroad_tags": ["tag one", "tag two", "tag three", "tag four", "tag five"],
        "front_summary": "2-3 compelling sentences explaining why this guide matters now and how a busy operator gets value fast.",
        "who_this_is_for": [
            {{"role": "Role 1", "challenge": "Specific pain point", "win": "Tangible outcome"}},
            {{"role": "Role 2", "challenge": "Specific pain point", "win": "Tangible outcome"}},
            {{"role": "Role 3", "challenge": "Specific pain point", "win": "Tangible outcome"}}
        ],
        "front_kpis": [
            {{"value": "8", "label": "Deep Playbook Chapters"}},
            {{"value": "9+", "label": "Charts & Visual Diagrams"}},
            {{"value": "10+", "label": "Tables, Prompts & Checklists"}}
        ],
        "gumroad_description": "Persuasive Markdown sales copy accurately describing this 20-30 page illustrated PDF playbook (do NOT claim ePub format). Include an opening hook, ### What You Will Learn bullet list, ### Who This Is For bullet list, and ### What Is Included section.",
        "chapters": [
            {{"title": "Chapter 1 crisp title", "focus": "1-sentence focus"}},
            {{"title": "Chapter 2 crisp title", "focus": "1-sentence focus"}},
            {{"title": "Chapter 3 crisp title", "focus": "1-sentence focus"}},
            {{"title": "Chapter 4 crisp title", "focus": "1-sentence focus"}},
            {{"title": "Chapter 5 crisp title", "focus": "1-sentence focus"}},
            {{"title": "Chapter 6 crisp title", "focus": "1-sentence focus"}},
            {{"title": "Chapter 7 crisp title", "focus": "1-sentence focus"}},
            {{"title": "Chapter 8 crisp title", "focus": "1-sentence focus"}}
        ]
    }}
    RULES:
    - price_usd MUST be an integer between 4 and 10 inclusive.
    - gumroad_tags MUST contain exactly 5 lowercase, high-intent Gumroad search tags (1-3 words each, no # symbol).
    - url_slug MUST be lowercase letters and hyphens only (2-4 meaningful words, NO random codes or dates).
    - Chapters MUST progress logically from Foundations -> Strategy -> Systems/Workflows -> Execution -> Measurement -> Pitfalls -> Scaling -> Governance/Action Plan, with zero overlap.
    """
    spec = _generate_json_with_fallback(client, outline_prompt)
    price_usd = clamp_price(spec.get("price_usd", 9), 4, 10)
    custom_slug = slugify(spec.get("url_slug") or spec["title"])
    gumroad_tags = _normalize_gumroad_tags(spec.get("gumroad_tags"), fallback_topic=niche_topic, limit=5)
    planned_chapters = (spec.get("chapters") or [])[:8]
    if len(planned_chapters) < 8:
        defaults = [
            {"title": "Foundations & Strategic Context", "focus": "Core principles and business case"},
            {"title": "Core Metrics & Diagnostic Audit", "focus": "Baseline KPIs and gap analysis"},
            {"title": "Designing the Operating Model", "focus": "Roles, ownership, and workflow architecture"},
            {"title": "Step-by-Step Implementation Framework", "focus": "Phased rollout from pilot to full team"},
            {"title": "AI & Automation Acceleration", "focus": "Practical workflows and tool stack"},
            {"title": "Execution Playbooks & Cadence", "focus": "Weekly rituals, SLAs, and reviews"},
            {"title": "Pitfalls, Risks & Troubleshooting", "focus": "Common failures and battle-tested fixes"},
            {"title": "Scaling & Long-Term Governance", "focus": "Quarterly optimization and executive reporting"},
        ]
        while len(planned_chapters) < 8:
            planned_chapters.append(defaults[len(planned_chapters)])

    # Step 2: Generate all 8 rich chapters
    chapters = []
    for idx, ch_info in enumerate(planned_chapters, start=1):
        vtype = VISUAL_TYPES_ROTATION[(idx - 1) % len(VISUAL_TYPES_ROTATION)]
        print(f"[EbookAgent] Writing Chapter {idx}/8: {ch_info['title']} (visual: {vtype})")
        try:
            ch_data = _generate_chapter(client, spec, idx, ch_info, vtype)
        except Exception as e:
            print(f"[EbookAgent] Structured generation failed for Chapter {idx}, using plain fallback: {e}")
            raw_text = generate_with_fallback(
                client,
                f"Write a practical 900-word chapter titled '{ch_info['title']}' for the B2B ebook '{spec['title']}'. Include concrete examples, formulas, and a 5-step checklist. Plain paragraphs separated by blank lines.",
                mime_type=None
            )
            paras = [p.strip() for p in raw_text.split("\n\n") if p.strip()]
            ch_data = {
                "chapter_label": f"CHAPTER {idx:02d}",
                "title": ch_info["title"],
                "hook": ch_info.get("focus", ""),
                "key_takeaways": ["Focus on measurable outcomes", "Standardize before scaling", "Review metrics weekly"],
                "sections": [
                    {"heading": "Core Concepts & Framework", "paragraphs": paras[:3] or [raw_text], "bullets": [], "callout": None},
                    {"heading": "Practical Execution", "paragraphs": paras[3:6], "bullets": [], "callout": None},
                    {"heading": "Optimization & Next Steps", "paragraphs": paras[6:], "bullets": [], "callout": None},
                ],
                "table": {"title": f"Table {idx}.1: Key Action Summary", "headers": ["Area", "Action", "Owner", "Cadence"],
                          "rows": [["Audit", "Review baseline data", "Ops Lead", "Weekly"],
                                   ["Execute", "Apply standard playbook", "Team", "Daily"],
                                   ["Review", "Track KPI variance", "Manager", "Monthly"]]},
                "visual": {"type": vtype, "title": ch_info["title"], "subtitle": "Illustrative benchmark"},
                "checklist": ["Define success metric", "Document current process", "Assign clear owner", "Run 14-day pilot", "Review results"],
                "quick_win": {"title": "Start Small Today", "body": "Pick one workflow bottleneck from this chapter and document its baseline metric in 15 minutes."}
            }
        # Ensure chapter label & visual type exist
        ch_data.setdefault("chapter_label", f"CHAPTER {idx:02d}")
        ch_data.setdefault("title", ch_info["title"])
        if not isinstance(ch_data.get("visual"), dict):
            ch_data["visual"] = {"type": vtype, "title": ch_info["title"], "subtitle": "Illustrative framework"}
        else:
            ch_data["visual"].setdefault("type", vtype)
        chapters.append(ch_data)
        time.sleep(1.2)

    # Step 3: Bonus Implementation Pack (Prompt Library + 30-60-90 Roadmap + Master KPI Scorecard)
    print("[EbookAgent] Generating Bonus Implementation Pack...")
    bonus_prompt = f"""
    Create the Bonus Implementation Pack for the B2B ebook "{spec['title']}" ({spec['subtitle']}).
    Return ONLY valid JSON:
    {{
      "intro": "2 crisp sentences introducing how to deploy these ready-to-use assets immediately.",
      "prompt_library": {{
        "title": "Bonus Table 1: Ready-to-Use AI Prompt Library",
        "headers": ["Use Case", "Copy-Paste Prompt", "Expected Output"],
        "rows": [
          ["Use case 1", "Detailed practical prompt with [PLACEHOLDERS]", "Concrete deliverable"],
          ["Use case 2", "...", "..."],
          ["Use case 3", "...", "..."],
          ["Use case 4", "...", "..."],
          ["Use case 5", "...", "..."],
          ["Use case 6", "...", "..."]
        ]
      }},
      "roadmap_table": {{
        "title": "Bonus Table 2: 30-60-90 Day Implementation Roadmap",
        "headers": ["Phase", "Key Milestones", "Owner", "Success KPI"],
        "rows": [
          ["Days 1-30 (Foundation)", "...", "...", "..."],
          ["Days 31-60 (Pilot & Refine)", "...", "...", "..."],
          ["Days 61-90 (Scale & Automate)", "...", "...", "..."],
          ["Day 90+ (Continuous Ops)", "...", "...", "..."]
        ]
      }},
      "roadmap_visual": {{
        "type": "line",
        "title": "Expected Operational Maturity Over 90 Days",
        "subtitle": "Illustrative benchmark comparing structured rollout vs ad-hoc execution",
        "y_label": "Readiness Score (%)",
        "unit": "%",
        "primary_name": "Structured Playbook",
        "secondary_name": "Ad-Hoc Approach",
        "labels": ["Day 1", "Day 15", "Day 30", "Day 45", "Day 60", "Day 90"],
        "values": [20, 36, 54, 69, 82, 94],
        "secondary_values": [20, 24, 28, 31, 34, 38]
      }},
      "scorecard_table": {{
        "title": "Bonus Table 3: Executive KPI Scorecard",
        "headers": ["KPI Metric", "Formula / Definition", "Target Benchmark", "Review Cadence"],
        "rows": [
          ["Metric 1", "...", "...", "Weekly"],
          ["Metric 2", "...", "...", "Weekly"],
          ["Metric 3", "...", "...", "Monthly"],
          ["Metric 4", "...", "...", "Monthly"],
          ["Metric 5", "...", "...", "Quarterly"]
        ]
      }}
    }}
    """
    bonus = _generate_json_with_fallback(client, bonus_prompt)

    os.makedirs("output/ebooks", exist_ok=True)
    pdf_path = f"output/ebooks/{custom_slug}.pdf"
    md_path = f"output/ebooks/{custom_slug}_listing.md"

    table_count = 0
    visual_count = 0
    styles = _build_styles()

    with tempfile.TemporaryDirectory(prefix="cloudplan_ebook_") as tmp_dir:
        # Step 4: Render cover + all Matplotlib visuals into temp directory
        pdf_cover_path = generate_pdf_cover(
            title=spec["title"],
            subtitle=spec["subtitle"],
            slug=custom_slug,
            output_path=os.path.join(tmp_dir, "pdf_cover.png"),
            tagline=spec.get("tagline") or "EXECUTIVE PLAYBOOK & FIELD GUIDE",
            highlights=[
                "8 In-Depth Playbook Chapters",
                "9+ Charts & Process Diagrams",
                "Frameworks, Tables & Checklists",
                "Prompt Library & 30-60-90 Plan",
            ],
        )

        chapter_visual_paths = {}
        for idx, ch in enumerate(chapters, start=1):
            vpath = os.path.join(tmp_dir, f"ch_{idx:02d}_visual.png")
            try:
                generate_chapter_visual(ch.get("visual", {}), vpath)
                chapter_visual_paths[idx] = vpath
                visual_count += 1
            except Exception as e:
                print(f"[EbookAgent] Visual render failed for Chapter {idx}: {e}")

        roadmap_visual_path = os.path.join(tmp_dir, "bonus_roadmap.png")
        has_roadmap_visual = False
        try:
            generate_chapter_visual(bonus.get("roadmap_visual", {"type": "line", "title": "90-Day Rollout Trajectory"}), roadmap_visual_path)
            has_roadmap_visual = True
            visual_count += 1
        except Exception as e:
            print(f"[EbookAgent] Bonus visual render failed: {e}")

        # Step 5: Assemble PDF using BaseDocTemplate + TableOfContents + NumberedCanvas
        cover_frame = Frame(0, 0, PAGE_W, PAGE_H, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id="cover_frame")
        body_frame = Frame(MARGIN_X, MARGIN_BOT, CONTENT_W, CONTENT_H, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id="body_frame")

        doc = EbookDocTemplate(
            pdf_path,
            pagesize=LETTER,
            title=spec["title"],
            author="CloudPlan Ops",
            subject=spec["subtitle"],
            pageTemplates=[
                PageTemplate(id="Cover", frames=[cover_frame]),
                PageTemplate(id="Body", frames=[body_frame]),
            ],
        )

        story = [
            # Page 1: Full-bleed illustrated cover
            Image(pdf_cover_path, width=PAGE_W, height=PAGE_H),
            NextPageTemplate("Body"),
            PageBreak(),

            # Page 2: Front Matter / Executive Overview
            _safe_para("WELCOME & EXECUTIVE OVERVIEW", styles["kicker"]),
            _safe_para(spec["title"], styles["front_title"]),
            _safe_para(spec["subtitle"], styles["front_sub"]),
            _make_kpi_strip(spec.get("front_kpis", []), styles),
            Spacer(1, 14),
            _safe_para("Why This Playbook Matters", styles["h2"]),
            _safe_para(spec.get("front_summary", ""), styles["body"]),
            Spacer(1, 6),
        ]

        who_rows = [
            [r.get("role", ""), r.get("challenge", ""), r.get("win", "")]
            for r in (spec.get("who_this_is_for") or [])
            if isinstance(r, dict)
        ]
        if who_rows:
            story.append(_safe_para("Who This Playbook Is Built For", styles["h2"]))
            wt = _make_styled_table(["Role", "Key Challenge", "Outcome After Reading"], who_rows, styles, [1.2, 2.0, 2.0])
            if wt:
                story.append(wt)
                table_count += 1
            story.append(Spacer(1, 12))

        story.append(_make_callout_box(
            "How to Get Maximum ROI in One Week",
            "Skim the Table of Contents first, read Chapters 1–2 to establish your baseline KPIs, then implement the **15-Minute Quick Win** and **Checklist** at the end of each chapter. Use the Bonus Prompt Library and 30-60-90 Day Roadmap at the back to roll the system out with your team.",
            styles,
            kind="tip"
        ))
        story.append(Spacer(1, 18))
        story.append(_safe_para(
            f"Published by **CloudPlan Ops** ({datetime.now(timezone.utc).strftime('%B %Y')})  •  Storefront: {store_url}\n"
            "Note: Charts marked as illustrative benchmarks model representative operational patterns for planning and education purposes. "
            "Adapt targets and formulas to your organization's historical data.",
            ParagraphStyle("Legal", parent=styles["caption"], alignment=TA_LEFT, fontSize=7.6, leading=11)
        ))
        story.append(PageBreak())

        # Page 3: Dynamic Table of Contents with real page numbers
        story.append(_safe_para("NAVIGATION", styles["kicker"]))
        story.append(_safe_para("Table of Contents", styles["front_title"]))
        story.append(Spacer(1, 6))
        toc = TableOfContents()
        toc.levelStyles = [
            ParagraphStyle(
                "TOCLevel0", fontName="Helvetica-Bold", fontSize=9.8,
                leading=17, textColor=HexColor(HEX_NAVY), leftIndent=4,
                spaceBefore=4, spaceAfter=2
            ),
        ]
        toc.dotsMinLevel = 0
        story.append(toc)
        story.append(Spacer(1, 22))
        story.append(_make_callout_box(
            "Inside the Bonus Implementation Pack",
            "Jump straight to the back of this playbook whenever you need ready-to-paste **AI prompts**, a phased **30-60-90 Day Rollout Roadmap**, or the **Executive KPI Scorecard** for weekly leadership reviews.",
            styles,
            kind="framework"
        ))
        story.append(PageBreak())

        # Chapters 1–8
        for idx, ch in enumerate(chapters, start=1):
            banner = _make_chapter_banner(
                ch.get("chapter_label", f"CHAPTER {idx:02d}"),
                ch.get("title", f"Chapter {idx}"),
                ch.get("hook", ""),
                styles,
                toc_key=f"ch_{idx}"
            )
            story.append(banner)
            story.append(Spacer(1, 10))

            if ch.get("key_takeaways"):
                story.append(_make_takeaways_box(ch["key_takeaways"], styles))
                story.append(Spacer(1, 6))

            sections = ch.get("sections") or []
            for s_idx, sec in enumerate(sections):
                heading = sec.get("heading", "")
                if heading:
                    story.append(_safe_para(heading, styles["h2"]))
                for p in sec.get("paragraphs") or []:
                    if str(p).strip():
                        story.append(_safe_para(p, styles["body"]))
                for b in sec.get("bullets") or []:
                    if str(b).strip():
                        story.append(_safe_para(f"▪  {b}", styles["bullet"]))
                if sec.get("bullets"):
                    story.append(Spacer(1, 4))

                callout = sec.get("callout")
                if isinstance(callout, dict) and callout.get("body"):
                    story.append(Spacer(1, 4))
                    story.append(KeepTogether([
                        _make_callout_box(callout.get("title", ""), callout.get("body", ""), styles, callout.get("kind", "tip"))
                    ]))
                    story.append(Spacer(1, 7))

                # Place chapter visual after Section 1
                if s_idx == 0 and idx in chapter_visual_paths:
                    v_spec = ch.get("visual") or {}
                    v_caption = f"Figure {idx}.1 — {v_spec.get('title', ch.get('title', 'Visual Framework'))}"
                    if v_spec.get("subtitle"):
                        v_caption += f" ({v_spec['subtitle']})"
                    img_flow = _scaled_image(chapter_visual_paths[idx], max_w=CONTENT_W, max_h=2.55 * inch)
                    img_flow.hAlign = "CENTER"
                    story.append(Spacer(1, 5))
                    story.append(KeepTogether([
                        img_flow,
                        _safe_para(v_caption, styles["caption"]),
                    ]))

                # Place chapter data table after Section 2
                if s_idx == 1 and isinstance(ch.get("table"), dict):
                    t_spec = ch["table"]
                    tbl = _make_styled_table(t_spec.get("headers", []), t_spec.get("rows", []), styles)
                    if tbl:
                        story.append(_safe_para(t_spec.get("title", f"Table {idx}.1: Framework Summary"), styles["table_title"]))
                        story.append(tbl)
                        story.append(Spacer(1, 8))
                        table_count += 1

            # Chapter Action Checklist + Quick Win
            bottom_blocks = []
            if ch.get("checklist"):
                ck_header = _safe_para("IMPLEMENTATION CHECKLIST", styles["table_title"])
                ck_rows = []
                for c_item in ch["checklist"]:
                    box_cell = Table([[""]], colWidths=[9], rowHeights=[9])
                    box_cell.setStyle(TableStyle([
                        ("BOX", (0, 0), (-1, -1), 1.0, HexColor(HEX_EMERALD_DARK)),
                        ("BACKGROUND", (0, 0), (-1, -1), HexColor("#FFFFFF")),
                        ("LEFTPADDING", (0, 0), (-1, -1), 0),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                        ("TOPPADDING", (0, 0), (-1, -1), 0),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                    ]))
                    ck_rows.append([box_cell, _safe_para(c_item, styles["check"])])
                ck_inner = Table(ck_rows, colWidths=[18, CONTENT_W - 42])
                ck_inner.setStyle(TableStyle([
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                ]))
                ck_box = Table([[[ck_header, Spacer(1, 2), ck_inner]]], colWidths=[CONTENT_W])
                ck_box.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), HexColor(HEX_ICE)),
                    ("BOX", (0, 0), (-1, -1), 0.5, HexColor(HEX_BORDER)),
                    ("LEFTPADDING", (0, 0), (-1, -1), 12),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 12),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ]))
                bottom_blocks.append(ck_box)
                bottom_blocks.append(Spacer(1, 7))

            qw = ch.get("quick_win")
            if isinstance(qw, dict) and qw.get("body"):
                bottom_blocks.append(_make_callout_box(qw.get("title", ""), qw.get("body", ""), styles, kind="quick_win"))

            if bottom_blocks:
                story.append(Spacer(1, 6))
                story.append(KeepTogether(bottom_blocks))

            story.append(PageBreak())

        # Bonus Implementation Pack
        bonus_banner = _make_chapter_banner(
            "BONUS IMPLEMENTATION PACK",
            "Templates, Prompts & 90-Day Roadmap",
            "Copy-paste assets to turn this playbook into live execution starting this week.",
            styles,
            toc_key="bonus_pack"
        )
        story.append(bonus_banner)
        story.append(Spacer(1, 10))
        if bonus.get("intro"):
            story.append(_safe_para(bonus["intro"], styles["body"]))

        # Bonus Table 1: Prompt Library
        pl = bonus.get("prompt_library") or {}
        if pl.get("headers") and pl.get("rows"):
            pl_tbl = _make_styled_table(pl["headers"], pl["rows"], styles, [1.1, 2.9, 1.2])
            if pl_tbl:
                story.append(_safe_para(pl.get("title", "Bonus Table 1: AI Prompt Library"), styles["table_title"]))
                story.append(pl_tbl)
                story.append(Spacer(1, 10))
                table_count += 1

        story.append(PageBreak())

        # Bonus Page 2: 30-60-90 Day Roadmap + Visual
        story.append(_safe_para("EXECUTION TIMELINE", styles["kicker"]))
        story.append(_safe_para("30-60-90 Day Rollout Plan", styles["front_title"]))
        if has_roadmap_visual:
            rv_img = _scaled_image(roadmap_visual_path, max_w=CONTENT_W, max_h=2.55 * inch)
            rv_img.hAlign = "CENTER"
            story.append(KeepTogether([
                rv_img,
                _safe_para("Figure 9.1 — Expected Operational Maturity Over 90 Days (Illustrative Benchmark)", styles["caption"]),
            ]))

        rm = bonus.get("roadmap_table") or {}
        if rm.get("headers") and rm.get("rows"):
            rm_tbl = _make_styled_table(rm["headers"], rm["rows"], styles, [1.25, 2.25, 0.9, 1.1])
            if rm_tbl:
                story.append(_safe_para(rm.get("title", "Bonus Table 2: 30-60-90 Day Roadmap"), styles["table_title"]))
                story.append(rm_tbl)
                story.append(Spacer(1, 10))
                table_count += 1

        story.append(PageBreak())

        # Final Page: Executive KPI Scorecard & Closing CTA
        story.append(_safe_para("MEASUREMENT & NEXT STEPS", styles["kicker"]))
        story.append(_safe_para("Executive KPI Scorecard", styles["front_title"]))
        sc = bonus.get("scorecard_table") or {}
        if sc.get("headers") and sc.get("rows"):
            sc_tbl = _make_styled_table(sc["headers"], sc["rows"], styles, [1.25, 2.05, 1.05, 0.85])
            if sc_tbl:
                story.append(_safe_para(sc.get("title", "Bonus Table 3: Executive KPI Scorecard"), styles["table_title"]))
                story.append(sc_tbl)
                story.append(Spacer(1, 18))
                table_count += 1

        cta_content = [
            _safe_para("READY TO GO FURTHER?", ParagraphStyle("CtaKick", parent=styles["kicker"], alignment=TA_CENTER)),
            _safe_para("Explore More CloudPlan Ops Playbooks", ParagraphStyle("CtaH", parent=styles["front_title"], fontSize=18, alignment=TA_CENTER)),
            _safe_para(
                f"Browse our growing library of practical B2B playbooks, templates, and AI workflow guides designed to save operators hours every week.\n\n**{store_url}**",
                styles["cta_center"]
            ),
        ]
        cta_box = Table([[cta_content]], colWidths=[CONTENT_W])
        cta_box.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), HexColor(HEX_MINT_BG)),
            ("BOX", (0, 0), (-1, -1), 1.5, HexColor(HEX_EMERALD)),
            ("LEFTPADDING", (0, 0), (-1, -1), 24),
            ("RIGHTPADDING", (0, 0), (-1, -1), 24),
            ("TOPPADDING", (0, 0), (-1, -1), 22),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 22),
        ]))
        story.append(Spacer(1, 40))
        story.append(cta_box)

        doc.multiBuild(
            story,
            canvasmaker=lambda *args, **kw: NumberedCanvas(*args, book_title=spec["title"], **kw)
        )
        page_count = doc.page

    word_count = _count_words_in_chapters(chapters, bonus)

    with open(md_path, "w", encoding="utf-8") as f:
        f.write(spec["gumroad_description"])

    print(
        f"[EbookAgent] Built '{pdf_path}': {page_count} pages, "
        f"{len(chapters)} chapters, {table_count} tables, {visual_count} visuals, ~{word_count} words."
    )

    return {
        "status": "created",
        "title": spec["title"],
        "subtitle": spec["subtitle"],
        "slug": custom_slug,
        "price_usd": price_usd,
        "tags": gumroad_tags,
        "pdf_file": pdf_path,
        "listing_file": md_path,
        "page_count": page_count,
        "chapter_count": len(chapters),
        "table_count": table_count,
        "visual_count": visual_count,
        "word_count": word_count,
    }
