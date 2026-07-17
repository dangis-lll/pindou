from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from pindou.core.models import Palette, PatternProject


def _cell_pixels(width: int, height: int, requested: int) -> int:
    return max(2, min(requested, 8000 // max(width, height)))


def export_pattern_png(
    project: PatternProject, palette: Palette, path: str | Path,
    *, show_codes: bool = True, cell_pixels: int = 28,
) -> Path:
    destination = Path(path)
    if destination.suffix.lower() != ".png": destination = destination.with_suffix(".png")
    grid = project.grid; lookup = palette.by_id(); cell = _cell_pixels(grid.width, grid.height, cell_pixels)
    margin = max(18, cell * 2); width = grid.width * cell + margin * 2; height = grid.height * cell + margin * 2
    image = Image.new("RGB", (width, height), "#F7F8F5"); draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=max(8, int(cell * 0.33)))
    for y in range(grid.height):
        for x in range(grid.width):
            color_id = grid.get(x, y); x0 = margin + x * cell; y0 = margin + y * cell
            fill = lookup[color_id].display_hex if color_id in lookup else "#ECEDE8"
            draw.rectangle((x0, y0, x0 + cell, y0 + cell), fill=fill, outline="#CDD1CC", width=1)
            if show_codes and cell >= 16 and color_id in lookup:
                foreground = "#F7F8F5" if sum(lookup[color_id].rgb) < 320 else "#202624"
                draw.text((x0 + cell / 2, y0 + cell / 2), lookup[color_id].code, fill=foreground, font=font, anchor="mm")
    board = project.board
    for x in range(board.columns, grid.width, board.columns):
        position = margin + x * cell; draw.line((position, margin, position, height - margin), fill="#1F6F5C", width=max(2, cell // 8))
    for y in range(board.rows, grid.height, board.rows):
        position = margin + y * cell; draw.line((margin, position, width - margin, position), fill="#1F6F5C", width=max(2, cell // 8))
    image.save(destination, format="PNG", optimize=True)
    return destination


def export_pattern_pdf(project: PatternProject, palette: Palette, path: str | Path) -> Path:
    destination = Path(path)
    if destination.suffix.lower() != ".pdf": destination = destination.with_suffix(".pdf")
    font_name = "Helvetica"
    for font_path in (Path("C:/Windows/Fonts/msyh.ttc"), Path("C:/Windows/Fonts/simhei.ttf")):
        if not font_path.is_file(): continue
        try:
            font_name = "PindouCJK"
            if font_name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(font_name, str(font_path), subfontIndex=0))
            break
        except Exception:
            font_name = "Helvetica"
    pdf = Canvas(str(destination), pagesize=A4, pageCompression=1); pdf.setTitle(project.name)
    lookup = palette.by_id(); board = project.board; page_width, page_height = A4
    total_pages = board.boards_x * board.boards_y; page_number = 0
    for board_y in range(board.boards_y):
        for board_x in range(board.boards_x):
            page_number += 1
            margin = 38.0; title_h = 42.0; footer_h = 24.0
            cols = min(board.columns, project.grid.width - board_x * board.columns)
            rows = min(board.rows, project.grid.height - board_y * board.rows)
            cell = min((page_width - margin * 2) / cols, (page_height - margin * 2 - title_h - footer_h) / rows)
            left = (page_width - cols * cell) / 2; grid_top = page_height - margin - title_h
            pdf.setFillColor(HexColor("#202624")); pdf.setFont(font_name, 13)
            pdf.drawString(margin, page_height - margin - 4, f"{project.name}  ·  底板 {board_x + 1},{board_y + 1}")
            pdf.setLineWidth(0.35); pdf.setStrokeColor(HexColor("#BFC5BF"))
            for y in range(rows):
                for x in range(cols):
                    gx, gy = board_x * board.columns + x, board_y * board.rows + y
                    color_id = project.grid.get(gx, gy); px = left + x * cell; py = grid_top - (y + 1) * cell
                    fill = lookup[color_id].display_hex if color_id in lookup else "#ECEDE8"
                    pdf.setFillColor(HexColor(fill)); pdf.rect(px, py, cell, cell, fill=1, stroke=1)
                    if color_id in lookup and cell >= 11:
                        foreground = "#F7F8F5" if sum(lookup[color_id].rgb) < 320 else "#202624"
                        font_size = max(4.5, cell * 0.25); pdf.setFillColor(HexColor(foreground)); pdf.setFont(font_name, font_size)
                        pdf.drawCentredString(px + cell / 2, py + (cell - font_size) / 2 + 1, lookup[color_id].code)
            pdf.setFillColor(HexColor("#59625F")); pdf.setFont(font_name, 8)
            pdf.drawCentredString(page_width / 2, margin / 2, f"第 {page_number} / {total_pages} 页  ·  {cols} × {rows} 格")
            pdf.showPage()
    pdf.save(); return destination
