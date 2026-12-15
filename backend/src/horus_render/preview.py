"""Page images of a PDF, for looking at.

A deliverable is judged by eye: the producer opens every page image before a version is
registered. `preview_pdf` writes one PNG per page and contact sheets that show the whole
deliverable at a glance.
"""

from __future__ import annotations

from pathlib import Path


def _clear(folder: Path) -> None:
    if not folder.is_dir():
        return
    for old in list(folder.glob("page-*.png")) + list(folder.glob("contact-*.png")):
        old.unlink()


def preview_pdf(pdf_path: Path | str, out_dir: Path | str, *, width: int | None = None, contact: bool = True) -> dict:
    """Write `page-NN.png` for every page of the PDF, and `contact-N.png` overview sheets.

    `width` is the pixel width of a page image; by default slides come out at 1920 px (their
    design size) and A4 pages at 1240 px. Returns {"pages": [paths], "contact": [paths]}.
    """
    import pymupdf

    pdf_path, out_dir = Path(pdf_path), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    _clear(out_dir)
    pages: list[Path] = []
    sheets: list[Path] = []
    with pymupdf.open(str(pdf_path)) as doc:
        digits = max(2, len(str(doc.page_count)))
        for index, page in enumerate(doc, 1):
            landscape = page.rect.width > page.rect.height
            target = width or (1920 if landscape else 1240)
            zoom = target / page.rect.width
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            path = out_dir / f"page-{index:0{digits}d}.png"
            pix.save(str(path))
            pages.append(path)
        if contact and doc.page_count:
            sheets = _contact_sheets(doc, out_dir)
    return {"pages": pages, "contact": sheets}


def _contact_sheets(doc, out_dir: Path) -> list[Path]:
    """Overview sheets: nine slides or eight A4 pages to a sheet, each with its page number."""
    import pymupdf

    first = doc[0].rect
    landscape = first.width > first.height
    cols, rows = (3, 3) if landscape else (4, 2)
    cell_w = 640.0 if landscape else 470.0
    cell_h = cell_w * first.height / first.width
    gap, label, margin = 18.0, 26.0, 24.0
    sheet_w = margin * 2 + cols * cell_w + (cols - 1) * gap
    sheet_h = margin * 2 + rows * (cell_h + label) + (rows - 1) * gap
    per_sheet = cols * rows
    out: list[Path] = []
    for start in range(0, doc.page_count, per_sheet):
        sheet = pymupdf.open()
        page = sheet.new_page(width=sheet_w, height=sheet_h)
        page.draw_rect(page.rect, color=None, fill=(0.93, 0.93, 0.94))
        for offset in range(per_sheet):
            pno = start + offset
            if pno >= doc.page_count:
                break
            col, row = offset % cols, offset // cols
            x = margin + col * (cell_w + gap)
            y = margin + row * (cell_h + label + gap)
            page.insert_text((x, y + 17), str(pno + 1), fontsize=15, fontname="helv", color=(0.2, 0.2, 0.22))
            rect = pymupdf.Rect(x, y + label, x + cell_w, y + label + cell_h)
            source = doc[pno]
            zoom = cell_w / source.rect.width
            # a picture of the page, not the page itself: placing the PDF page as a form mis-sizes some embedded fonts
            page.insert_image(rect, pixmap=source.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False))
            page.draw_rect(rect, color=(0.6, 0.6, 0.62), width=0.6)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(1, 1), alpha=False)
        path = out_dir / f"contact-{start // per_sheet + 1}.png"
        pix.save(str(path))
        sheet.close()
        out.append(path)
    return out
