import os
import textwrap
from PIL import Image, ImageDraw, ImageFont

def _load_font(size: int, bold: bool = False):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()

def _draw_grid(draw: ImageDraw.ImageDraw, width: int, height: int, step: int = 48):
    grid_color = (40, 92, 138)
    for x in range(0, width, step):
        draw.line([(x, 0), (x, height)], fill=grid_color, width=1)
    for y in range(0, height, step):
        draw.line([(0, y), (width, y)], fill=grid_color, width=1)

def generate_cover_and_thumbnail(title: str, subtitle: str, slug: str) -> dict:
    os.makedirs("output/covers", exist_ok=True)
    cover_path = f"output/covers/cover_{slug}.png"
    thumb_path = f"output/covers/thumb_{slug}.png"

    navy = (22, 58, 92)
    emerald = (16, 185, 129)
    white = (255, 255, 255)
    slate = (195, 214, 232)

    # 1. Horizontal Cover (1280x720)
    cover = Image.new("RGB", (1280, 720), navy)
    draw = ImageDraw.Draw(cover)
    _draw_grid(draw, 1280, 720, step=64)

    draw.rectangle([80, 120, 260, 162], fill=emerald)
    draw.text((100, 129), "CLOUDPLAN OPS", fill=(10, 30, 50), font=_load_font(20, bold=True))

    title_font = _load_font(54, bold=True)
    sub_font = _load_font(28, bold=False)

    y_pos = 210
    for line in textwrap.wrap(title, width=26)[:3]:
        draw.text((80, y_pos), line, fill=white, font=title_font)
        y_pos += 68

    draw.rectangle([80, y_pos + 16, 380, y_pos + 22], fill=emerald)
    y_pos += 48

    for line in textwrap.wrap(subtitle, width=48)[:3]:
        draw.text((80, y_pos), line, fill=slate, font=sub_font)
        y_pos += 40

    draw.rounded_rectangle([940, 150, 1190, 570], radius=18, fill=(16, 42, 68), outline=emerald, width=3)
    draw.text((985, 195), "PDF PLAYBOOK", fill=emerald, font=_load_font(22, bold=True))
    for i in range(4):
        bar_y = 280 + (i * 55)
        bar_w = [140, 180, 120, 165][i]
        draw.rounded_rectangle([980, bar_y, 980 + bar_w, bar_y + 22], radius=6, fill=(79, 129, 189) if i % 2 == 0 else emerald)

    cover.save(cover_path, format="PNG")

    # 2. Square Thumbnail (600x600)
    thumb = Image.new("RGB", (600, 600), navy)
    tdraw = ImageDraw.Draw(thumb)
    _draw_grid(tdraw, 600, 600, step=50)

    tdraw.rounded_rectangle([195, 70, 405, 112], radius=20, fill=emerald)
    tdraw.text((225, 80), "PDF PLAYBOOK", fill=(10, 30, 50), font=_load_font(18, bold=True))

    t_font = _load_font(40, bold=True)
    ty = 175
    for line in textwrap.wrap(title, width=18)[:4]:
        bbox = tdraw.textbbox((0, 0), line, font=t_font)
        tw = bbox[2] - bbox[0]
        tdraw.text(((600 - tw) / 2, ty), line, fill=white, font=t_font)
        ty += 52

    tdraw.text((215, 515), "CloudPlan Ops", fill=slate, font=_load_font(22, bold=False))
    thumb.save(thumb_path, format="PNG")

    return {"cover_path": cover_path, "thumb_path": thumb_path}
