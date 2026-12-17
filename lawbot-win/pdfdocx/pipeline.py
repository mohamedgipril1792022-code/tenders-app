# -*- coding: utf-8 -*-
"""PDF (text layer or scan) to editable RTL Word."""
import os
import tempfile

from . import docx_writer, layout, poppler


def pdf_to_docx(pdf_path, out_path=None, use_ocr="auto", ocr_fn=None,
                body_size=14.0, report=None):
    """Convert one PDF to .docx. Returns (out_path, stats)."""
    stats = {"pages": 0, "mode": "", "words": 0, "tables": 0, "paragraphs": 0,
             "ocr_pages": 0, "suspects": []}
    if out_path is None:
        out_path = os.path.splitext(pdf_path)[0] + ".docx"

    text_ok, mode, pages = poppler.has_text_layer(pdf_path)
    if use_ocr == "always" or (use_ocr == "auto" and not text_ok):
        if ocr_fn is None:
            raise RuntimeError("no text layer and no OCR function supplied")
        pages = ocr_fn(pdf_path)
        mode = "ocr"
        stats["ocr_pages"] = len(pages)
    else:
        pages, mode = poppler.read_pdf(pdf_path)
    stats["mode"] = mode
    stats["pages"] = len(pages)

    blocks = []
    pw = ph = 0.0
    for no, w, h, lines in pages:
        pw = pw or w
        ph = ph or h
        page_blocks = layout.build_blocks(lines, page_width=w or 595.0,
                                          page_height=h or 842.0, page=no,
                                          detect_tables=(mode != "ocr"))
        blocks.extend(page_blocks)
        stats["words"] += sum(len(l.words) for l in lines)
    blocks = layout.join_paragraphs(blocks, pw or 595.0)
    stats["tables"] = sum(1 for b in blocks if b.kind == "table")
    stats["paragraphs"] = sum(1 for b in blocks if b.kind == "p")

    if mode == "ocr":
        for b in blocks:
            if b.kind == "p":
                b.size = 14.0
                b.heading = bool(b.align == "center" and len(b.text) < 70)
    source_body = 12.0
    sizes = [b.size for b in blocks if b.kind == "p" and not b.heading and b.size]
    if sizes:
        sizes.sort()
        source_body = sizes[len(sizes) // 2]

    docx_writer.build_docx(blocks, out_path,
                           page_width_pt=pw or 595.0, page_height_pt=ph or 842.0,
                           body_size=body_size, source_body_pt=source_body)
    if report is not None:
        report(blocks, stats)
    return out_path, stats
