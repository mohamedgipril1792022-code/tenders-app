# -*- coding: utf-8 -*-
"""Write blocks out as a right-to-left Word document."""
import subprocess
import os

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

AR_FONT = "Traditional Arabic"
LATIN_FONT = "Times New Roman"

_ALIGN = {
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
    "left": WD_ALIGN_PARAGRAPH.LEFT,
}


def _el(tag, **attrs):
    e = OxmlElement(tag)
    for k, v in attrs.items():
        e.set(qn(k), str(v))
    return e


def _rtl_paragraph(p, align="right"):
    pPr = p._p.get_or_add_pPr()
    pPr.append(_el("w:bidi"))
    p.alignment = _ALIGN.get(align, WD_ALIGN_PARAGRAPH.RIGHT)


def _rtl_run(run, size=None, bold=None, font=None):
    font = font or AR_FONT
    rPr = run._r.get_or_add_rPr()
    rPr.append(_el("w:rtl"))
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    rFonts.set(qn("w:cs"), font)
    rFonts.set(qn("w:ascii"), LATIN_FONT)
    rFonts.set(qn("w:hAnsi"), LATIN_FONT)
    if size:
        run.font.size = Pt(size)
        szCs = OxmlElement("w:szCs")
        szCs.set(qn("w:val"), str(int(size * 2)))
        rPr.append(szCs)
    if bold:
        run.bold = True
        rPr.append(_el("w:bCs"))


def new_document(page_width_pt=595.0, page_height_pt=842.0):
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = LATIN_FONT
    st.font.size = Pt(14)
    rpr = st.element.get_or_add_rPr()
    rpr.append(_el("w:rtl"))
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.append(fonts)
    fonts.set(qn("w:cs"), AR_FONT)
    fonts.set(qn("w:ascii"), LATIN_FONT)
    fonts.set(qn("w:hAnsi"), LATIN_FONT)

    sec = doc.sections[0]
    sec.page_width = Pt(page_width_pt)
    sec.page_height = Pt(page_height_pt)
    sec.left_margin = Cm(2.5)
    sec.right_margin = Cm(2.5)
    sec.top_margin = Cm(2.2)
    sec.bottom_margin = Cm(2.2)
    sectPr = sec._sectPr
    sectPr.append(_el("w:bidi"))
    return doc


def add_paragraph(doc, text, size=14.0, align="right", bold=False, space_after=6):
    p = doc.add_paragraph()
    _rtl_paragraph(p, align)
    run = p.add_run(text)
    _rtl_run(run, size=size, bold=bold)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.space_before = Pt(0)
    return p


def add_table(doc, rows, size=12.0):
    if not rows:
        return None
    cols = max(len(r) for r in rows)
    table = doc.add_table(rows=len(rows), cols=cols)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    tblPr = table._tbl.tblPr
    tblPr.append(_el("w:bidiVisual"))
    for ri, row in enumerate(rows):
        for ci in range(cols):
            cell = table.cell(ri, ci)
            txt = row[ci] if ci < len(row) else ""
            cell.text = ""
            p = cell.paragraphs[0]
            _rtl_paragraph(p, "right")
            run = p.add_run(txt)
            _rtl_run(run, size=size)
    return table


def page_break(doc):
    p = doc.add_paragraph()
    p.add_run().add_break(WD_BREAK.PAGE)


def build_docx(blocks, out_path, page_width_pt=595.0, page_height_pt=842.0,
               body_size=14.0, source_body_pt=12.0):
    """Write blocks (from layout.build_blocks) into a .docx file."""
    doc = new_document(page_width_pt, page_height_pt)
    scale = body_size / (source_body_pt or 12.0)
    current_page = None
    for b in blocks:
        if current_page is not None and b.page != current_page:
            page_break(doc)
        current_page = b.page
        if b.kind == "table":
            add_table(doc, b.rows, size=max(9.0, body_size - 2))
            continue
        size = body_size
        if b.size and source_body_pt:
            size = max(9.0, min(28.0, b.size * scale))
        if b.heading:
            size = max(size, body_size + 2)
        add_paragraph(doc, b.text, size=size, align=b.align, bold=b.heading)
    doc.save(out_path)
    return out_path


def docx_to_pdf(docx_path, outdir=None):
    outdir = outdir or os.path.dirname(os.path.abspath(docx_path))
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", outdir, docx_path],
                   capture_output=True, text=True)
    pdf = os.path.join(outdir, os.path.splitext(os.path.basename(docx_path))[0] + ".pdf")
    return pdf if os.path.exists(pdf) else None
