"""Small generated scans for the page-reading finding detectors: neutral sentences drawn with PIL."""
from typing import List

from PIL import Image, ImageDraw, ImageFont

PAGE_INCHES = (8.5, 11)


def render_lines(lines: List[str], dpi: int = 150) -> Image.Image:
    """A white page with ``lines`` in black, text about 12 pt high at ``dpi``."""
    width, height = round(PAGE_INCHES[0] * dpi), round(PAGE_INCHES[1] * dpi)
    image = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=round(dpi / 6))
    for n, line in enumerate(lines):
        draw.text((dpi, dpi + n * round(dpi / 3.5)), line, fill=0, font=font)
    return image


def make_scan(path, pages: List[List[str]], dpi: int = 150) -> str:
    """A picture-only PDF: one embedded picture per page, as a scanner makes it."""
    images = [render_lines(lines, dpi).convert("RGB") for lines in pages]
    images[0].save(str(path), "PDF", resolution=dpi, save_all=True, append_images=images[1:])
    return str(path)


TSV_HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def render_page(items, dpi: int = 150, tilt: float = 0.0):
    """A page built from ``items``, top to bottom, and where each word landed.

    Items: ``("text", sentence)``, ``("heading", words)`` (twice the size), ``("number", "12")``
    (a page number, centred, small), ``("rule",)`` (a thin horizontal line across the page),
    ``("picture",)`` (a large dark block), ``("gap",)`` (an empty line).
    Returns ``(image, lines)``: ``lines[n]`` is ``[(word, (left, top, width, height)), ...]`` for
    item ``n`` (empty for rules, pictures and gaps), in the picture's pixels. ``tilt`` turns the
    finished page by that many degrees (word boxes are then those of the upright page).
    """
    width, height = round(PAGE_INCHES[0] * dpi), round(PAGE_INCHES[1] * dpi)
    image = Image.new("L", (width, height), 255)
    draw = ImageDraw.Draw(image)
    body = ImageFont.load_default(size=round(dpi / 6))
    big = ImageFont.load_default(size=round(dpi / 3))
    small = ImageFont.load_default(size=round(dpi / 8))
    y = dpi
    lines = []
    for item in items:
        kind = item[0]
        words = []
        if kind in ("text", "heading", "number"):
            font = {"text": body, "heading": big, "number": small}[kind]
            x = dpi if kind != "number" else width // 2
            if kind == "number":
                y = height - dpi // 2
            for word in item[1].split():
                left, top, right, bottom = draw.textbbox((x, y), word, font=font)
                draw.text((x, y), word, fill=0, font=font)
                words.append((word, (left, top, right - left, bottom - top)))
                x = right + round(dpi / 12)
            y += round(dpi / 3.5) * (2 if kind == "heading" else 1)
        elif kind == "rule":
            draw.rectangle((dpi, y + dpi // 12, width - dpi, y + dpi // 12 + 1), fill=0)
            y += round(dpi / 3.5)
        elif kind == "picture":
            draw.rectangle((dpi, y, width - dpi, y + 2 * dpi), fill=40)
            y += 2 * dpi + round(dpi / 3.5)
        else:
            y += round(dpi / 3.5)
        lines.append(words)
    if tilt:
        image = image.rotate(tilt, resample=Image.BICUBIC, fillcolor=255)
    return image, lines


def page_tsv(lines, read=None, readings=None, conf: float = 96.0) -> str:
    """Tesseract TSV for the word boxes of ``render_page``: only the items in ``read`` (default all),
    item ``n`` read as ``readings[n]`` (a sentence, spread over the same boxes) when given."""
    rows = [TSV_HEADER, "1\t1\t0\t0\t0\t0\t0\t0\t100\t100\t-1\t"]
    readings = readings or {}
    for n, words in enumerate(lines):
        if not words or (read is not None and n not in read):
            continue
        texts = readings[n].split() if n in readings else [w for w, _ in words]
        boxes = [box for _, box in words]
        for k, text in enumerate(texts):
            left, top, w, h = boxes[min(k, len(boxes) - 1)]
            rows.append(f"5\t1\t{n + 1}\t1\t1\t{k + 1}\t{left}\t{top}\t{w}\t{h}\t{conf}\t{text}")
    return "\n".join(rows) + "\n"
