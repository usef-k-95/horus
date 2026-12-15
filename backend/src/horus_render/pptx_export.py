"""An image-backed PowerPoint copy of a rendered deck.

The PDF is the designed artefact. This copy exists for people who must present from PowerPoint
or keep a deck in a slide library: every slide is the rendered page as a full-bleed picture, with
the speaker notes attached. Nothing on it can be edited as text, and that is said plainly wherever
the copy is offered.
"""

from __future__ import annotations

from pathlib import Path


def export_pptx(page_images: list[Path], out_path: Path | str, *, notes: dict[str, str] | None = None, title: str = "", rtl: bool = False) -> Path:
    try:
        from pptx import Presentation
        from pptx.util import Emu
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError("python-pptx is not installed, so the PowerPoint copy cannot be written (the PDF is unaffected)") from exc

    out_path = Path(out_path)
    prs = Presentation()
    prs.slide_width = Emu(12192000)   # 13.333 in: 16:9
    prs.slide_height = Emu(6858000)   # 7.5 in
    blank = prs.slide_layouts[6]
    notes = notes or {}
    for index, image in enumerate(page_images, 1):
        slide = prs.slides.add_slide(blank)
        slide.shapes.add_picture(str(image), 0, 0, width=prs.slide_width, height=prs.slide_height)
        text = (notes.get(str(index)) or "").strip()
        if text:
            frame = slide.notes_slide.notes_text_frame
            frame.text = text
            if rtl:
                for paragraph in frame.paragraphs:
                    paragraph._p.get_or_add_pPr().set("rtl", "1")  # noqa: SLF001 (python-pptx has no public setter)
    props = prs.core_properties
    props.title = title or "Horus"
    props.author = "Horus"
    props.comments = "Image-backed copy. The PDF is the designed artefact."
    out_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out_path))
    return out_path
