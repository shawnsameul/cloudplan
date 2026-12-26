import os
import textwrap
import math
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from matplotlib import font_manager
from PIL import Image, ImageDraw, ImageFont

# Cohesive CloudPlan Ops visual brand palette
NAVY = "#0F2942"
NAVY_MID = "#1B4368"
SLATE_BLUE = "#2B6CB0"
EMERALD = "#10B981"
EMERALD_DARK = "#059669"
AMBER = "#F59E0B"
CORAL = "#EF4444"
INDIGO = "#6366F1"
TEXT_DARK = "#1E293B"
TEXT_MUTED = "#64748B"
GRID_LIGHT = "#E2E8F0"
BG_SOFT = "#F8FAFC"
SERIES_COLORS = [EMERALD, SLATE_BLUE, NAVY_MID, AMBER, INDIGO, CORAL]


def _load_font(size: int, bold: bool = False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    try:
        weight = "bold" if bold else "normal"
        found = font_manager.findfont(
            font_manager.FontProperties(family="DejaVu Sans", weight=weight)
        )
        if found and os.path.exists(found):
            return ImageFont.truetype(found, size)
    except Exception:
        pass
    return ImageFont.load_default()


def _vertical_gradient(width: int, height: int, top_rgb, bottom_rgb) -> Image.Image:
    img = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(img)
    for y in range(height):
        t = y / max(1, height - 1)
        r = int(top_rgb[0] + (bottom_rgb[0] - top_rgb[0]) * t)
        g = int(top_rgb[1] + (bottom_rgb[1] - top_rgb[1]) * t)
        b = int(top_rgb[2] + (bottom_rgb[2] - top_rgb[2]) * t)
        draw.line([(0, y), (width, y)], fill=(r, g, b))
    return img


def _draw_grid(draw: ImageDraw.ImageDraw, width: int, height: int, step: int = 56, color=(34, 76, 115)):
    for x in range(0, width, step):
        draw.line([(x, 0), (x, height)], fill=color, width=1)
    for y in range(0, height, step):
        draw.line([(0, y), (width, y)], fill=color, width=1)


def generate_pdf_cover(
    title: str,
    subtitle: str,
    slug: str,
    output_path: str | None = None,
    tagline: str = "EXECUTIVE PLAYBOOK & FIELD GUIDE",
    highlights: list | None = None
) -> str:
    """Generate a high-resolution US Letter portrait cover (1275x1650 px)."""
    os.makedirs("output/covers", exist_ok=True)
    if not output_path:
        output_path = f"output/covers/pdf_cover_{slug}.png"

    W, H = 1275, 1650
    img = _vertical_gradient(W, H, (12, 33, 54), (24, 64, 102))
    draw = ImageDraw.Draw(img, "RGBA")

    # Subtle geometric grid + glowing accent circles
    _draw_grid(draw, W, H, step=75, color=(255, 255, 255, 14))
    draw.ellipse([830, -180, 1520, 510], fill=(16, 185, 129, 32))
    draw.ellipse([-220, 1210, 480, 1910], fill=(43, 108, 176, 48))

    # Left vertical emerald accent bar
    draw.rectangle([0, 0, 26, H], fill=(16, 185, 129, 255))

    # Top brand header
    draw.rounded_rectangle([96, 108, 410, 164], radius=28, fill=(16, 185, 129, 255))
    draw.text((130, 120), "CLOUDPLAN OPS", fill=(10, 28, 46, 255), font=_load_font(26, bold=True))
    draw.text((438, 124), "PREMIUM EDITION", fill=(186, 210, 232, 255), font=_load_font(22, bold=False))

    # Tagline
    draw.text((96, 285), tagline.upper()[:46], fill=(52, 211, 153, 255), font=_load_font(24, bold=True))

    # Title block
    title_font = _load_font(76, bold=True)
    y_pos = 345
    for line in textwrap.wrap(title, width=18)[:4]:
        draw.text((96, y_pos), line, fill=(255, 255, 255, 255), font=title_font)
        y_pos += 94

    # Accent divider
    draw.rectangle([96, y_pos + 24, 340, y_pos + 34], fill=(16, 185, 129, 255))
    y_pos += 68

    # Subtitle
    sub_font = _load_font(34, bold=False)
    for line in textwrap.wrap(subtitle, width=36)[:4]:
        draw.text((96, y_pos), line, fill=(214, 228, 242, 255), font=sub_font)
        y_pos += 50

    # Mini graphic preview card (charts + table motif)
    card_top = max(y_pos + 70, 950)
    card_bottom = min(card_top + 310, 1340)
    draw.rounded_rectangle([96, card_top, W - 96, card_bottom], radius=24, fill=(10, 28, 46, 220), outline=(79, 129, 189, 120), width=2)

    # Mini chart inside card
    bar_x0 = 148
    bar_base = card_bottom - 52
    bar_heights = [64, 102, 86, 134, 162, 195]
    for i, bh in enumerate(bar_heights):
        bx = bar_x0 + i * 74
        col = (16, 185, 129, 255) if i >= 4 else (79, 129, 189, 210)
        draw.rounded_rectangle([bx, bar_base - bh, bx + 48, bar_base], radius=8, fill=col)

    # Right side inside card: key playbook highlights
    items = highlights or [
        "8 In-Depth Playbook Chapters",
        "Data Charts & Process Diagrams",
        "Ready-to-Use Tables & Checklists",
        "Prompt Library & 30-60-90 Plan",
    ]
    hl_font = _load_font(25, bold=False)
    hy = card_top + 52
    for item in items[:4]:
        draw.ellipse([650, hy + 8, 668, hy + 26], fill=(16, 185, 129, 255))
        draw.text((686, hy), str(item)[:34], fill=(235, 243, 250, 255), font=hl_font)
        hy += 56

    # Footer bar
    draw.line([(96, 1465), (W - 96, 1465)], fill=(255, 255, 255, 45), width=2)
    draw.text((96, 1498), "CLOUDPLAN OPS PUBLISHING", fill=(255, 255, 255, 220), font=_load_font(23, bold=True))
    draw.text((96, 1536), "Frameworks  |  Templates  |  Operational Systems", fill=(180, 204, 228, 220), font=_load_font(20, bold=False))

    draw.rounded_rectangle([W - 350, 1492, W - 96, 1554], radius=12, fill=(255, 255, 255, 26), outline=(16, 185, 129, 220), width=2)
    draw.text((W - 318, 1509), "ILLUSTRATED PDF", fill=(52, 211, 153, 255), font=_load_font(21, bold=True))

    img.convert("RGB").save(output_path, format="PNG", optimize=True)
    return output_path


def generate_cover_and_thumbnail(title: str, subtitle: str, slug: str, page_count: int | None = None) -> dict:
    """Generate polished Gumroad cover (1280x720) and square thumbnail (600x600)."""
    os.makedirs("output/covers", exist_ok=True)
    cover_path = f"output/covers/cover_{slug}.png"
    thumb_path = f"output/covers/thumb_{slug}.png"

    badge_text = f"{page_count}-PAGE PDF PLAYBOOK" if page_count else "VISUAL PDF PLAYBOOK"

    # 1. Horizontal Cover (1280x720)
    cover = _vertical_gradient(1280, 720, (12, 33, 54), (24, 64, 102))
    draw = ImageDraw.Draw(cover, "RGBA")
    _draw_grid(draw, 1280, 720, step=64, color=(255, 255, 255, 14))
    draw.ellipse([900, -140, 1420, 380], fill=(16, 185, 129, 34))
    draw.rectangle([0, 0, 16, 720], fill=(16, 185, 129, 255))

    draw.rounded_rectangle([76, 86, 300, 128], radius=21, fill=(16, 185, 129, 255))
    draw.text((99, 95), "CLOUDPLAN OPS", fill=(10, 28, 46, 255), font=_load_font(20, bold=True))
    draw.text((322, 98), badge_text, fill=(186, 210, 232, 255), font=_load_font(18, bold=True))

    title_font = _load_font(48, bold=True)
    sub_font = _load_font(25, bold=False)

    y_pos = 188
    for line in textwrap.wrap(title, width=21)[:3]:
        draw.text((76, y_pos), line, fill=(255, 255, 255, 255), font=title_font)
        y_pos += 62

    draw.rectangle([76, y_pos + 16, 340, y_pos + 23], fill=(16, 185, 129, 255))
    y_pos += 46

    for line in textwrap.wrap(subtitle, width=42)[:3]:
        draw.text((76, y_pos), line, fill=(214, 228, 242, 255), font=sub_font)
        y_pos += 38

    # Mini feature pills along bottom left
    pills = ["Charts & Diagrams", "Data Tables", "Templates & Prompts"]
    px = 76
    pill_font = _load_font(17, bold=True)
    for pill in pills:
        bbox = draw.textbbox((0, 0), pill, font=pill_font)
        pw = (bbox[2] - bbox[0]) + 34
        draw.rounded_rectangle([px, 594, px + pw, 634], radius=10, fill=(255, 255, 255, 22), outline=(16, 185, 129, 170), width=2)
        draw.text((px + 17, 603), pill, fill=(235, 245, 255, 255), font=pill_font)
        px += pw + 14

    # Mockup book card on right (shifted right for generous title breathing room)
    draw.rounded_rectangle([934, 124, 1220, 604], radius=20, fill=(6, 18, 30, 130))
    draw.rounded_rectangle([922, 112, 1208, 592], radius=20, fill=(14, 38, 62, 255), outline=(16, 185, 129, 230), width=3)
    draw.text((954, 152), "INSIDE THIS GUIDE", fill=(52, 211, 153, 255), font=_load_font(19, bold=True))

    bar_base = 395
    for i, bh in enumerate([58, 92, 78, 124, 148]):
        bx = 956 + i * 44
        col = (16, 185, 129, 255) if i >= 3 else (79, 129, 189, 230)
        draw.rounded_rectangle([bx, bar_base - bh, bx + 30, bar_base], radius=6, fill=col)

    for j in range(3):
        ly = 432 + j * 36
        lw = [194, 166, 210][j]
        draw.rounded_rectangle([954, ly, 954 + lw, ly + 15], radius=6, fill=(195, 214, 232, 95))

    cover.convert("RGB").save(cover_path, format="PNG", optimize=True)

    # 2. Square Thumbnail (600x600)
    thumb = _vertical_gradient(600, 600, (12, 33, 54), (24, 64, 102))
    tdraw = ImageDraw.Draw(thumb, "RGBA")
    _draw_grid(tdraw, 600, 600, step=50, color=(255, 255, 255, 14))
    tdraw.ellipse([360, -100, 720, 260], fill=(16, 185, 129, 36))
    tdraw.rectangle([0, 0, 600, 12], fill=(16, 185, 129, 255))

    short_badge = f"{page_count}-PAGE PDF" if page_count else "PDF PLAYBOOK"
    tdraw.rounded_rectangle([185, 58, 415, 102], radius=22, fill=(16, 185, 129, 255))
    b_font = _load_font(19, bold=True)
    bb = tdraw.textbbox((0, 0), short_badge, font=b_font)
    tdraw.text(((600 - (bb[2] - bb[0])) / 2, 69), short_badge, fill=(10, 28, 46, 255), font=b_font)

    t_font = _load_font(38, bold=True)
    ty = 150
    for line in textwrap.wrap(title, width=18)[:4]:
        bbox = tdraw.textbbox((0, 0), line, font=t_font)
        tw = bbox[2] - bbox[0]
        tdraw.text(((600 - tw) / 2, ty), line, fill=(255, 255, 255, 255), font=t_font)
        ty += 49

    # Mini accent chart strip
    base_y = 472
    for i, bh in enumerate([22, 36, 30, 48, 60]):
        bx = 192 + i * 44
        col = (16, 185, 129, 255) if i >= 3 else (79, 129, 189, 220)
        tdraw.rounded_rectangle([bx, base_y - bh, bx + 28, base_y], radius=6, fill=col)

    footer_font = _load_font(20, bold=True)
    fb = tdraw.textbbox((0, 0), "CLOUDPLAN OPS", font=footer_font)
    tdraw.text(((600 - (fb[2] - fb[0])) / 2, 518), "CLOUDPLAN OPS", fill=(195, 214, 232, 235), font=footer_font)
    thumb.convert("RGB").save(thumb_path, format="PNG", optimize=True)

    return {"cover_path": cover_path, "thumb_path": thumb_path}


def _to_float(val, default: float = 0.0) -> float:
    try:
        return float(str(val).replace(",", "").replace("$", "").replace("%", "").strip())
    except (TypeError, ValueError):
        return default


def _style_axes(ax, title: str, subtitle: str = ""):
    ax.set_facecolor(BG_SOFT)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    ax.tick_params(colors=TEXT_DARK, labelsize=8.5)
    ax.set_title(title, loc="left", fontsize=12, fontweight="bold", color=NAVY, pad=20 if subtitle else 10)
    if subtitle:
        ax.text(0, 1.03, subtitle, transform=ax.transAxes, fontsize=8.5, color=TEXT_MUTED)


def generate_chapter_visual(spec: dict, output_path: str) -> str:
    """Render a crisp 200-DPI Matplotlib chart or diagram from a structured spec."""
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    vtype = str(spec.get("type", "bar")).strip().lower()
    title = str(spec.get("title") or "Framework Benchmark").strip()
    subtitle = str(spec.get("subtitle") or "").strip()
    x_label = str(spec.get("x_label") or "").strip()
    y_label = str(spec.get("y_label") or "").strip()
    labels = [str(x) for x in (spec.get("labels") or [])][:7]
    values = [_to_float(v, 0.0) for v in (spec.get("values") or [])][:7]
    secondary = [_to_float(v, 0.0) for v in (spec.get("secondary_values") or [])][:7]
    primary_name = str(spec.get("primary_name") or "Target / Optimized").strip()
    secondary_name = str(spec.get("secondary_name") or "Baseline").strip()
    unit = str(spec.get("unit") or "").strip()
    unit_disp = f" {unit}" if (unit and unit[0].isalpha()) else unit

    fig = None
    try:
        if vtype == "process":
            steps = spec.get("steps") or []
            if not steps and labels:
                steps = [{"title": lbl, "detail": ""} for lbl in labels]
            steps = steps[:5] or [
                {"title": "Audit", "detail": "Baseline current workflow"},
                {"title": "Design", "detail": "Map owners & KPIs"},
                {"title": "Execute", "detail": "Run standardized SOP"},
                {"title": "Optimize", "detail": "Measure & iterate weekly"},
            ]
            n = len(steps)
            fig, ax = plt.subplots(figsize=(8.2, 3.0), dpi=200)
            fig.patch.set_facecolor("white")
            ax.set_facecolor("white")
            ax.set_xlim(0, 10)
            ax.set_ylim(0, 3.4)
            ax.axis("off")

            ax.text(0.15, 3.05, title, fontsize=12.5, fontweight="bold", color=NAVY, va="center")
            if subtitle:
                ax.text(0.15, 2.70, subtitle, fontsize=8.5, color=TEXT_MUTED, va="center")

            gap = 0.28
            total_gap = gap * (n - 1)
            box_w = (9.6 - total_gap) / n
            box_h = 1.95
            y0 = 0.42

            for i, st in enumerate(steps):
                x0 = 0.2 + i * (box_w + gap)
                st_title = str(st.get("title", f"Step {i+1}") if isinstance(st, dict) else st)
                st_detail = str(st.get("detail", "") if isinstance(st, dict) else "")
                accent = SERIES_COLORS[i % len(SERIES_COLORS)]

                card = FancyBboxPatch(
                    (x0, y0), box_w, box_h,
                    boxstyle="round,pad=0.05,rounding_size=0.14",
                    linewidth=1.4, edgecolor=accent, facecolor=BG_SOFT
                )
                ax.add_patch(card)
                badge = FancyBboxPatch(
                    (x0 + 0.14, y0 + box_h - 0.44), 0.56, 0.30,
                    boxstyle="round,pad=0.02,rounding_size=0.08",
                    linewidth=0, facecolor=accent
                )
                ax.add_patch(badge)
                ax.text(x0 + 0.42, y0 + box_h - 0.29, f"0{i+1}", fontsize=8.5, fontweight="bold",
                        color="white", ha="center", va="center")

                wrapped_t = textwrap.fill(st_title, width=max(10, int(box_w * 9)))
                ax.text(x0 + 0.14, y0 + box_h - 0.72, wrapped_t, fontsize=9, fontweight="bold",
                        color=NAVY, ha="left", va="top")

                if st_detail:
                    wrapped_d = textwrap.fill(st_detail, width=max(12, int(box_w * 11)))
                    ax.text(x0 + 0.14, y0 + 0.76, wrapped_d, fontsize=7.6, color=TEXT_DARK,
                            ha="left", va="top", linespacing=1.35)

                if i < n - 1:
                    arrow = FancyArrowPatch(
                        (x0 + box_w + 0.03, y0 + box_h / 2),
                        (x0 + box_w + gap - 0.03, y0 + box_h / 2),
                        arrowstyle="-|>,head_width=4,head_length=5",
                        color=NAVY_MID, linewidth=1.6
                    )
                    ax.add_patch(arrow)

        elif vtype == "matrix":
            points = spec.get("points") or []
            if not points and labels:
                points = [{"label": lbl, "x": (i * 22 + 20) % 85 + 10, "y": (i * 31 + 35) % 80 + 15}
                          for i, lbl in enumerate(labels)]
            points = points[:6] or [
                {"label": "Quick Wins", "x": 28, "y": 80},
                {"label": "Core Bets", "x": 76, "y": 78},
                {"label": "Low Priority", "x": 26, "y": 24},
                {"label": "Over-Engineered", "x": 75, "y": 26},
            ]
            fig, ax = plt.subplots(figsize=(7.8, 3.6), dpi=200)
            fig.patch.set_facecolor("white")
            ax.set_xlim(0, 100)
            ax.set_ylim(0, 100)
            # Quadrant shading
            ax.axvspan(0, 50, ymin=0.5, ymax=1.0, color="#ECFDF5", alpha=0.85)
            ax.axvspan(50, 100, ymin=0.5, ymax=1.0, color="#EFF6FF", alpha=0.85)
            ax.axvspan(0, 50, ymin=0.0, ymax=0.5, color="#F8FAFC", alpha=0.85)
            ax.axvspan(50, 100, ymin=0.0, ymax=0.5, color="#FFFBEB", alpha=0.85)
            ax.axvline(50, color="#94A3B8", linestyle="--", linewidth=1.1)
            ax.axhline(50, color="#94A3B8", linestyle="--", linewidth=1.1)

            q_style = dict(fontsize=7.6, fontweight="bold", color=TEXT_MUTED)
            ax.text(4, 93, "HIGH IMPACT / LOW EFFORT", **q_style)
            ax.text(96, 93, "STRATEGIC BETS", ha="right", **q_style)
            ax.text(4, 5, "DEFER / AUTOMATE", **q_style)
            ax.text(96, 5, "RE-EVALUATE", ha="right", **q_style)

            for i, pt in enumerate(points):
                px = max(8, min(92, _to_float(pt.get("x", 50), 50)))
                py = max(12, min(88, _to_float(pt.get("y", 50), 50)))
                lbl = textwrap.shorten(str(pt.get("label", f"Item {i+1}")), width=20, placeholder="…")
                col = SERIES_COLORS[i % len(SERIES_COLORS)]
                ax.scatter([px], [py], s=180, color=col, edgecolor="white", linewidth=2, zorder=4)
                offset_x = 0
                ha = "center"
                if px > 78:
                    ha = "right"
                    offset_x = -2
                elif px < 22:
                    ha = "left"
                    offset_x = 2
                text_y = py - 8.5 if py > 80 else py + 4.8
                ax.text(px + offset_x, text_y, lbl, fontsize=8, fontweight="bold", color=NAVY, ha=ha, zorder=5)

            _style_axes(ax, title, subtitle)
            ax.set_xlabel(x_label or "Implementation Effort (Low → High)", fontsize=9, color=TEXT_DARK, labelpad=6)
            ax.set_ylabel(y_label or "Business Impact (Low → High)", fontsize=9, color=TEXT_DARK, labelpad=6)
            ax.set_xticks([])
            ax.set_yticks([])

        elif vtype == "funnel":
            if not labels or len(values) != len(labels):
                labels = ["Awareness", "Qualified", "Evaluated", "Implemented", "Scaled"]
                values = [100, 68, 45, 28, 16]
            n = len(labels)
            max_v = max(values) if max(values) > 0 else 1
            fig, ax = plt.subplots(figsize=(7.8, 3.2), dpi=200)
            fig.patch.set_facecolor("white")
            ax.set_facecolor("white")
            ax.set_xlim(-60, 60)
            ax.set_ylim(-0.6, n + 0.6)
            ax.axis("off")

            ax.text(-58, n + 0.35, title, fontsize=12, fontweight="bold", color=NAVY, va="center")
            if subtitle:
                ax.text(-58, n - 0.02, subtitle, fontsize=8.3, color=TEXT_MUTED, va="center")

            for i in range(n):
                y = (n - 1) - i
                frac = max(0.24, values[i] / max_v)
                half_w = frac * 48
                col = SERIES_COLORS[i % len(SERIES_COLORS)]
                rect = FancyBboxPatch(
                    (-half_w, y - 0.34), half_w * 2, 0.68,
                    boxstyle="round,pad=0.02,rounding_size=0.10",
                    linewidth=0, facecolor=col
                )
                ax.add_patch(rect)
                val_str = f"{values[i]:g}{unit_disp}"
                ax.text(0, y, f"{labels[i]}  —  {val_str}", fontsize=8.8, fontweight="bold",
                        color="white", ha="center", va="center")

        elif vtype == "line":
            if not labels or len(values) != len(labels):
                labels = ["Month 1", "Month 2", "Month 3", "Month 4", "Month 5", "Month 6"]
                values = [18, 30, 44, 62, 76, 89]
                secondary = [15, 20, 24, 27, 30, 32]
            x = list(range(len(labels)))
            fig, ax = plt.subplots(figsize=(8.0, 3.3), dpi=200)
            fig.patch.set_facecolor("white")
            _style_axes(ax, title, subtitle)
            ax.grid(axis="y", color=GRID_LIGHT, linestyle="-", linewidth=0.8, zorder=0)

            ax.plot(x, values, color=EMERALD, linewidth=2.6, marker="o", markersize=6.5, label=primary_name, zorder=4)
            ax.fill_between(x, values, color=EMERALD, alpha=0.13, zorder=2)

            if secondary and len(secondary) == len(labels):
                ax.plot(x, secondary, color=SLATE_BLUE, linewidth=2.0, linestyle="--", marker="s",
                        markersize=5, label=secondary_name, zorder=3)
                ax.legend(frameon=False, fontsize=8.2, loc="upper left")

            for xi, yi in zip(x, values):
                ax.annotate(f"{yi:g}{unit_disp}", (xi, yi), textcoords="offset points", xytext=(0, 8),
                            ha="center", fontsize=7.6, fontweight="bold", color=NAVY)

            ax.set_xticks(x)
            ax.set_xticklabels([textwrap.fill(lbl, width=12) for lbl in labels], fontsize=8.2)
            if y_label:
                ax.set_ylabel(y_label, fontsize=9, color=TEXT_DARK)
            all_y = values + (secondary if len(secondary) == len(labels) else [])
            max_y = max(all_y) if all_y and max(all_y) > 0 else 100
            min_y = min(all_y) if all_y else 0
            if min_y >= 0:
                ax.set_ylim(0, max_y * 1.24)
            else:
                ax.margins(y=0.22)

        elif vtype == "barh":
            if not labels or len(values) != len(labels):
                labels = ["Process Clarity", "Automation", "KPI Visibility", "Team Adoption", "Feedback Loops"]
                values = [84, 72, 68, 56, 49]
            fig, ax = plt.subplots(figsize=(8.0, 3.3), dpi=200)
            fig.patch.set_facecolor("white")
            _style_axes(ax, title, subtitle)
            ax.grid(axis="x", color=GRID_LIGHT, linestyle="-", linewidth=0.8, zorder=0)

            y_pos = list(range(len(labels)))
            wrapped_labels = [textwrap.fill(lbl, width=22) for lbl in labels]
            colors = [EMERALD if v == max(values) else SLATE_BLUE for v in values]
            bars = ax.barh(y_pos, values, color=colors, height=0.58, zorder=3)
            ax.set_yticks(y_pos)
            ax.set_yticklabels(wrapped_labels, fontsize=8.4)
            ax.invert_yaxis()
            max_v = max(values) if max(values) > 0 else 1
            for bar, val in zip(bars, values):
                ax.text(val + max_v * 0.02, bar.get_y() + bar.get_height() / 2,
                        f"{val:g}{unit_disp}", va="center", fontsize=8.2, fontweight="bold", color=NAVY)
            ax.set_xlim(0, max_v * 1.22)
            if x_label:
                ax.set_xlabel(x_label, fontsize=9, color=TEXT_DARK)

        else:  # default vertical "bar"
            if not labels or len(values) != len(labels):
                labels = ["Q1", "Q2", "Q3", "Q4"]
                values = [24, 41, 63, 82]
            x = list(range(len(labels)))
            fig, ax = plt.subplots(figsize=(8.0, 3.3), dpi=200)
            fig.patch.set_facecolor("white")
            _style_axes(ax, title, subtitle)
            ax.grid(axis="y", color=GRID_LIGHT, linestyle="-", linewidth=0.8, zorder=0)

            colors = [EMERALD if v == max(values) else NAVY_MID for v in values]
            if secondary and len(secondary) == len(labels):
                w = 0.36
                bars1 = ax.bar([i + w / 2 for i in x], values, width=w, color=EMERALD, label=primary_name, zorder=3)
                bars2 = ax.bar([i - w / 2 for i in x], secondary, width=w, color="#94A3B8", label=secondary_name, zorder=3)
                for b, v in zip(bars1, values):
                    ax.text(b.get_x() + b.get_width() / 2, v, f"{v:g}{unit_disp}", ha="center", va="bottom",
                            fontsize=7.3, fontweight="bold", color=NAVY)
                for b, v in zip(bars2, secondary):
                    ax.text(b.get_x() + b.get_width() / 2, v, f"{v:g}{unit_disp}", ha="center", va="bottom",
                            fontsize=7.0, color=TEXT_MUTED)
                ax.legend(frameon=False, fontsize=8.2, loc="upper left")
            else:
                bars = ax.bar(x, values, color=colors, width=0.55, zorder=3)
                for b, v in zip(bars, values):
                    ax.text(b.get_x() + b.get_width() / 2, v, f"{v:g}{unit_disp}", ha="center", va="bottom",
                            fontsize=8.2, fontweight="bold", color=NAVY)

            ax.set_xticks(x)
            ax.set_xticklabels([textwrap.fill(lbl, width=13) for lbl in labels], fontsize=8.2)
            if y_label:
                ax.set_ylabel(y_label, fontsize=9, color=TEXT_DARK)
            all_y = values + (secondary if len(secondary) == len(labels) else [])
            max_y = max(all_y) if all_y and max(all_y) > 0 else 100
            min_y = min(all_y) if all_y else 0
            if min_y >= 0:
                ax.set_ylim(0, max_y * 1.24)
            else:
                ax.margins(y=0.22)

        fig.savefig(output_path, format="PNG", dpi=200, bbox_inches="tight", pad_inches=0.2, facecolor="white")
    finally:
        if fig is not None:
            plt.close(fig)

    return output_path
