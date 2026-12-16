# -*- coding: utf-8 -*-
"""Turn the text of one PDF or photo into a clean .docx."""
import os
import tempfile

from pdfdocx import docx_writer, layout, ocr, pipeline, poppler

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp", ".heic"}


def blocks_text(blocks):
    out = []
    for b in blocks:
        if b.kind == "table":
            for row in b.rows:
                out.append(" | ".join(c for c in row if c.strip()))
        else:
            out.append(b.text)
    return "\n".join(out)


def convert_file(src_path, out_dir=None, ocr_engine="auto", body_size=14.0):
    """Convert one PDF or image into .docx (and .pdf when LibreOffice exists)."""
    out_dir = out_dir or tempfile.mkdtemp(prefix="lawbot-")
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(src_path))[0]
    ext = os.path.splitext(src_path)[1].lower()
    collected = {}
    result = {"source": src_path, "docx": None, "pdf": None, "text": "", "stats": {},
              "engine": "", "blocks": []}

    def keep(blocks, stats):
        collected["blocks"] = blocks
        collected["stats"] = stats

    if ext == ".pdf":
        out_docx = os.path.join(out_dir, base + " - Word.docx")
        _, stats = pipeline.pdf_to_docx(src_path, out_docx, ocr_fn=ocr.ocr_pdf,
                                        body_size=body_size, report=keep)
        result["stats"] = stats
        result["engine"] = stats.get("mode", "")
    elif ext in IMAGE_EXT:
        pages, used = ocr.ocr_image_file(src_path, engine=ocr_engine)
        out_docx = os.path.join(out_dir, base + " - Word.docx")
        blocks = layout.build_blocks(pages[0][3], 595.0, 842.0, 1)
        docx_writer.build_docx(blocks, out_docx)
        result["stats"] = {"pages": 1, "mode": used, "words": sum(len(l.words) for l in pages[0][3]),
                           "tables": 0, "paragraphs": len(blocks), "ocr_pages": 1}
        result["engine"] = used
        collected["blocks"] = blocks
    else:
        raise ValueError("unsupported file type: %s" % ext)

    result["docx"] = out_docx
    result["blocks"] = collected.get("blocks", [])
    result["text"] = blocks_text(result["blocks"])
    pdf = docx_writer.docx_to_pdf(out_docx, out_dir)
    result["pdf"] = pdf
    return result
