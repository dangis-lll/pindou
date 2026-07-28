from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from pindou.core.models import Palette, PatternProject


_FONT_PATHS = (
    Path("C:/Windows/Fonts/msyh.ttc"),
    Path("C:/Windows/Fonts/simhei.ttf"),
    Path("C:/Windows/Fonts/arial.ttf"),
)


def _cell_pixels(width: int, height: int, requested: int) -> int:
    """Keep exports manageable while retaining enough pixels for crisp labels."""
    return max(4, min(requested, 12000 // max(width, height)))


def _pil_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in _FONT_PATHS:
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size=size)
            except OSError:
                continue
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size=size)
    except OSError:
        return ImageFont.load_default()


def _pdf_font() -> str:
    for path in _FONT_PATHS:
        if not path.is_file():
            continue
        try:
            font_name = "PindouCJK"
            if font_name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(font_name, str(path), subfontIndex=0))
            return font_name
        except Exception:
            continue
    return "Helvetica"


def usage_rows(project: PatternProject, palette: Palette) -> list[tuple[str, str, int]]:
    """Return used colors in palette order as (code, display color, quantity)."""
    counts = project.grid.counts()
    rows = [
        (color.code, color.display_hex, counts[color.id])
        for color in palette.colors
        if counts.get(color.id, 0) > 0
    ]
    known_ids = set(palette.by_id())
    for color_id in sorted(counts.keys() - known_ids):
        rows.append((color_id.partition(":")[2] or color_id, "#ECEDE8", counts[color_id]))
    return rows


def coordinate_marks(start: int, end: int) -> list[int]:
    """Return global boundary coordinates at ten-cell intervals."""
    first = ((max(0, start) + 9) // 10) * 10
    return list(range(first, max(first, end) + 1, 10)) if first <= end else []


def _pdf_code_font_size(cell: float, code: str) -> float:
    return max(2.2, min(cell * 0.34, cell * 1.5 / max(2, len(code))))


def export_pattern_png(
    project: PatternProject,
    palette: Palette,
    path: str | Path,
    *,
    show_codes: bool = True,
    cell_pixels: int = 56,
) -> Path:
    destination = Path(path)
    if destination.suffix.lower() != ".png":
        destination = destination.with_suffix(".png")

    grid = project.grid
    lookup = palette.by_id()

    if not show_codes:
        cell = _cell_pixels(grid.width, grid.height, cell_pixels)
        width = grid.width * cell
        height = grid.height * cell
        image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        for y in range(grid.height):
            for x in range(grid.width):
                color_id = grid.get(x, y)
                if color_id is None or color_id not in lookup:
                    continue
                x0 = x * cell
                y0 = y * cell
                draw.rectangle((x0, y0, x0 + cell, y0 + cell), fill=lookup[color_id].display_hex)
        image.save(destination, format="PNG", optimize=True, dpi=(300, 300))
        return destination

    usages = usage_rows(project, palette)
    cell = _cell_pixels(grid.width, grid.height, cell_pixels)
    margin = max(36, cell * 2)
    grid_pixel_width = grid.width * cell
    grid_pixel_height = grid.height * cell
    base_width = grid_pixel_width + margin * 2
    base_height = grid_pixel_height + margin * 2

    usage_font_size = max(16, int(cell * 0.34))
    usage_font = _pil_font(usage_font_size)
    usage_title_font = _pil_font(max(19, int(cell * 0.42)))
    usage_padding = max(24, cell)
    item_width = max(190, cell * 4)
    row_height = max(36, int(cell * 0.76))
    canvas_width = max(base_width, min(1200, item_width * max(1, min(4, len(usages))) + usage_padding * 2))
    usage_columns = max(1, min(max(1, len(usages)), (canvas_width - usage_padding * 2) // item_width))
    usage_row_count = math.ceil(len(usages) / usage_columns) if usages else 0
    usage_header_height = max(46, int(cell * 0.9))
    usage_height = usage_padding * 2 + usage_header_height + usage_row_count * row_height
    height = base_height + usage_height

    image = Image.new("RGB", (canvas_width, height), "#F7F8F5")
    draw = ImageDraw.Draw(image)
    code_font = _pil_font(max(14, int(cell * 0.33)))
    axis_font = _pil_font(max(16, int(cell * 0.38)))
    grid_left = (canvas_width - grid_pixel_width) // 2
    grid_top = margin
    grid_right = grid_left + grid_pixel_width
    grid_bottom = grid_top + grid_pixel_height

    for y in range(grid.height):
        for x in range(grid.width):
            color_id = grid.get(x, y)
            x0 = grid_left + (grid.width - 1 - x) * cell
            y0 = grid_top + y * cell
            fill = lookup[color_id].display_hex if color_id in lookup else "#ECEDE8"
            draw.rectangle((x0, y0, x0 + cell, y0 + cell), fill=fill, outline="#CDD1CC", width=max(1, cell // 40))
            if show_codes and cell >= 16 and color_id in lookup:
                foreground = "#F7F8F5" if sum(lookup[color_id].rgb) < 320 else "#202624"
                draw.text(
                    (x0 + cell / 2, y0 + cell / 2),
                    lookup[color_id].code,
                    fill=foreground,
                    font=code_font,
                    anchor="mm",
                )

    board = project.board
    for x in range(board.columns, grid.width, board.columns):
        position = grid_left + (grid.width - x) * cell
        draw.line((position, grid_top, position, grid_bottom), fill="#1F6F5C", width=max(2, cell // 8))
    for y in range(board.rows, grid.height, board.rows):
        position = grid_top + y * cell
        draw.line((grid_left, position, grid_right, position), fill="#1F6F5C", width=max(2, cell // 8))

    axis_offset = max(18, int(cell * 0.65))
    axis_color = "#46534D"
    for x in coordinate_marks(0, grid.width):
        position = grid_left + (grid.width - x) * cell
        draw.line((position, grid_top - 8, position, grid_top), fill=axis_color, width=max(1, cell // 40))
        draw.text((position, grid_top - axis_offset), str(x), fill=axis_color, font=axis_font, anchor="mm")
    for y in coordinate_marks(0, grid.height):
        position = grid_top + y * cell
        draw.line((grid_left - 8, position, grid_left, position), fill=axis_color, width=max(1, cell // 40))
        draw.text((grid_left - axis_offset, position), str(y), fill=axis_color, font=axis_font, anchor="mm")
    draw.text((grid_left - axis_offset, grid_top - axis_offset), "X", fill=axis_color, font=axis_font, anchor="mm")
    draw.text((grid_left - axis_offset, grid_bottom + axis_offset), "Y", fill=axis_color, font=axis_font, anchor="mm")

    legend_top = base_height
    draw.line((usage_padding, legend_top, canvas_width - usage_padding, legend_top), fill="#CDD1CC", width=max(1, cell // 32))
    total_beads = sum(count for _, _, count in usages)
    draw.text(
        (usage_padding, legend_top + usage_padding),
        f"颜色用量统计  ·  {len(usages)} 色  ·  共 {total_beads} 颗",
        fill="#202624",
        font=usage_title_font,
        anchor="la",
    )
    first_row_y = legend_top + usage_padding + usage_header_height
    for index, (code, display_hex, count) in enumerate(usages):
        row = index // usage_columns
        column = index % usage_columns
        x = usage_padding + column * item_width
        y = first_row_y + row * row_height
        swatch = max(22, int(row_height * 0.62))
        swatch_top = y + (row_height - swatch) // 2
        draw.rounded_rectangle(
            (x, swatch_top, x + swatch, swatch_top + swatch),
            radius=max(2, swatch // 7),
            fill=display_hex,
            outline="#AEB5AF",
            width=max(1, cell // 40),
        )
        draw.text(
            (x + swatch + max(10, cell // 5), y + row_height / 2),
            f"{code}  × {count}",
            fill="#202624",
            font=usage_font,
            anchor="lm",
        )

    image.save(destination, format="PNG", optimize=True, dpi=(300, 300))
    return destination


def export_pattern_pdf(project: PatternProject, palette: Palette, path: str | Path) -> Path:
    destination = Path(path)
    if destination.suffix.lower() != ".pdf":
        destination = destination.with_suffix(".pdf")

    font_name = _pdf_font()
    pdf = Canvas(str(destination), pagesize=A4, pageCompression=1)
    pdf.setTitle(project.name)
    lookup = palette.by_id()
    board = project.board
    usages = usage_rows(project, palette)
    page_width, page_height = A4

    statistics_columns = 3
    statistics_rows_per_column = 30
    statistics_per_page = statistics_columns * statistics_rows_per_column
    statistics_pages = max(1, math.ceil(len(usages) / statistics_per_page))
    pattern_pages = board.boards_x * board.boards_y
    total_pages = pattern_pages + statistics_pages
    page_number = 0

    for board_y in range(board.boards_y):
        for board_x in range(board.boards_x):
            page_number += 1
            margin = 38.0
            title_h = 42.0
            footer_h = 24.0
            axis_space = 18.0
            cols = min(board.columns, project.grid.width - board_x * board.columns)
            rows = min(board.rows, project.grid.height - board_y * board.rows)
            cell = min(
                (page_width - margin * 2 - axis_space) / cols,
                (page_height - margin * 2 - title_h - footer_h - axis_space) / rows,
            )
            left = (page_width - cols * cell) / 2
            grid_top = page_height - margin - title_h - axis_space

            pdf.setFillColor(HexColor("#202624"))
            pdf.setFont(font_name, 13)
            pdf.drawString(margin, page_height - margin - 4, f"{project.name}  ·  底板 {board_x + 1},{board_y + 1}")
            pdf.setLineWidth(0.35)
            pdf.setStrokeColor(HexColor("#BFC5BF"))
            for y in range(rows):
                for x in range(cols):
                    gx = board_x * board.columns + x
                    gy = board_y * board.rows + y
                    color_id = project.grid.get(gx, gy)
                    px = left + (cols - 1 - x) * cell
                    py = grid_top - (y + 1) * cell
                    fill = lookup[color_id].display_hex if color_id in lookup else "#ECEDE8"
                    pdf.setFillColor(HexColor(fill))
                    pdf.rect(px, py, cell, cell, fill=1, stroke=1)
                    if color_id in lookup:
                        foreground = "#F7F8F5" if sum(lookup[color_id].rgb) < 320 else "#202624"
                        code = lookup[color_id].code
                        font_size = _pdf_code_font_size(cell, code)
                        pdf.setFillColor(HexColor(foreground))
                        pdf.setFont(font_name, font_size)
                        pdf.drawCentredString(
                            px + cell / 2,
                            py + (cell - font_size) / 2 + 1,
                            code,
                        )

            start_x = board_x * board.columns
            start_y = board_y * board.rows
            pdf.setFillColor(HexColor("#46534D"))
            pdf.setStrokeColor(HexColor("#46534D"))
            pdf.setFont(font_name, 8)
            for coordinate in coordinate_marks(start_x, start_x + cols):
                position = left + (cols - 1 - (coordinate - start_x)) * cell
                pdf.line(position, grid_top, position, grid_top + 4)
                pdf.drawCentredString(position, grid_top + 7, str(coordinate))
            for coordinate in coordinate_marks(start_y, start_y + rows):
                position = grid_top - (coordinate - start_y) * cell
                pdf.line(left - 4, position, left, position)
                pdf.drawRightString(left - 7, position - 3, str(coordinate))
            pdf.drawString(left + cols * cell + 7, grid_top + 7, "X")
            pdf.drawRightString(left - 7, grid_top - rows * cell - 12, "Y")
            pdf.setFillColor(HexColor("#59625F"))
            pdf.setFont(font_name, 8)
            pdf.drawCentredString(
                page_width / 2,
                margin / 2,
                f"第 {page_number} / {total_pages} 页  ·  {cols} × {rows} 格  ·  颜色用量统计见末页",
            )
            pdf.showPage()

    total_beads = sum(count for _, _, count in usages)
    for statistics_page in range(statistics_pages):
        page_number += 1
        start = statistics_page * statistics_per_page
        page_usages = usages[start : start + statistics_per_page]
        margin = 42.0
        pdf.setFillColor(HexColor("#202624"))
        pdf.setFont(font_name, 16)
        pdf.drawString(margin, page_height - margin, f"{project.name}  ·  颜色用量统计")
        pdf.setFillColor(HexColor("#59625F"))
        pdf.setFont(font_name, 9)
        pdf.drawString(margin, page_height - margin - 20, f"共 {len(usages)} 色  ·  共 {total_beads} 颗")

        column_width = (page_width - margin * 2) / statistics_columns
        first_row_y = page_height - margin - 55
        row_height = 22.5
        for index, (code, display_hex, count) in enumerate(page_usages):
            column = index // statistics_rows_per_column
            row = index % statistics_rows_per_column
            x = margin + column * column_width
            y = first_row_y - row * row_height
            pdf.setFillColor(HexColor(display_hex))
            pdf.setStrokeColor(HexColor("#AEB5AF"))
            pdf.rect(x, y - 10, 13, 13, fill=1, stroke=1)
            pdf.setFillColor(HexColor("#202624"))
            pdf.setFont(font_name, 9)
            pdf.drawString(x + 20, y - 7, code)
            pdf.setFillColor(HexColor("#46534D"))
            pdf.drawRightString(x + column_width - 16, y - 7, f"× {count}")

        pdf.setFillColor(HexColor("#59625F"))
        pdf.setFont(font_name, 8)
        pdf.drawCentredString(page_width / 2, margin / 2, f"第 {page_number} / {total_pages} 页")
        pdf.showPage()

    pdf.save()
    return destination
