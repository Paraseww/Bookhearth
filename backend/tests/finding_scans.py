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
