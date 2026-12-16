# -*- coding: utf-8 -*-
"""Reading a PDF with poppler, page by page, keeping word geometry.

Three extraction modes are tried in order, because no single poppler mode
works on every PDF:

  a) pdftotext -bbox-layout   words + boxes (most PDFs)
  b) pdftohtml -xml           fragments + font size + boxes (PDFs where (a) is empty)
  c) pdftotext -layout        text only, columns kept as spaces (last resort)

If all three give almost nothing the page has no text layer and the caller
should go to OCR instead.

Poppler hands back Arabic in visual order: letters reversed inside a word and
words laid out left to right.  Each line is therefore re-ordered here, using
the Arabic dictionary as evidence for which orientation the line is in, and
the page majority as a tie-break for lines that carry no evidence at all.
"""
import html
import re
import subprocess

from . import textfix


class Word:
    __slots__ = ("text", "x0", "x1", "top", "bottom", "size", "conf")

    def __init__(self, text, x0, x1, top, bottom, size, conf=100.0):
        self.conf = conf
        self.text = text
        self.x0 = x0
        self.x1 = x1
        self.top = top
        self.bottom = bottom
        self.size = size

    def __repr__(self):
        return "Word(%r,%.1f-%.1f)" % (self.text, self.x0, self.x1)


class Line:
    __slots__ = ("words", "page", "x0", "x1", "top", "bottom", "size", "mirrored", "rtl")

    def __init__(self, words, page, mirrored=False):
        self.words = words
        self.page = page
        self.mirrored = mirrored
        self.rtl = mirrored
        if words:
            self.x0 = min(w.x0 for w in words)
            self.x1 = max(w.x1 for w in words)
            self.top = min(w.top for w in words)
            self.bottom = max(w.bottom for w in words)
            self.size = max(w.size for w in words) or 0.0
        else:
            self.x0 = self.x1 = self.top = self.bottom = self.size = 0.0

    @property
    def text(self):
        return " ".join(w.text for w in self.words)

    def __repr__(self):
        return "Line(%r)" % self.text


def _run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.stdout


def page_count(pdf_path):
    out = _run(["pdfinfo", pdf_path])
    m = re.search(r"^Pages:\s+(\d+)", out, re.M)
    return int(m.group(1)) if m else 0


_DICT = [None]


def _dict():
    if _DICT[0] is None:
        _DICT[0] = textfix.load_dict() or set()
    return _DICT[0]


def _merge_visual(words):
    """Join fragments that belong to one word (kashida / glyph gaps).

    Merging happens in visual order, before any un-mirroring, so a word split
    into two pieces still comes out whole after the reversal.
    """
    if len(words) < 2:
        return words
    d = _dict()
    out = [words[0]]
    for w in words[1:]:
        prev = out[-1]
        gap = w.x0 - prev.x1
        size = max(prev.size, w.size) or 10.0
        if (gap < 0.12 * size
                and textfix.ARABIC_RE.search(prev.text)
                and textfix.ARABIC_RE.search(w.text)):
            prev.text = prev.text + w.text
            prev.x1 = max(prev.x1, w.x1)
            prev.top = min(prev.top, w.top)
            prev.bottom = max(prev.bottom, w.bottom)
            prev.size = max(prev.size, w.size)
        else:
            out.append(w)
    return out


def _drop_marks(words):
    """Drop fragments that are only a stray diacritic or a stretch character."""
    return [w for w in words if not textfix.MARKS_ONLY_RE.match(w.text)]


def _merge_rows(raw_lines):
    """Group fragments that sit on the same baseline into one row."""
    items = []
    for words in raw_lines:
        if not words:
            continue
        top = min(w.top for w in words)
        size = max(w.size for w in words) or 10.0
        items.append([top, size, words])
    items.sort(key=lambda it: it[0])
    rows = []
    for top, size, words in items:
        if rows and abs(top - rows[-1][0]) <= max(2.0, 0.35 * size):
            rows[-1][2].extend(words)
            rows[-1][1] = max(rows[-1][1], size)
        else:
            rows.append([top, size, list(words)])
    return [(r[0], r[1], r[2]) for r in rows]


def _assemble_page(raw_lines, page_no):
    """Decide orientation per row (page majority breaks ties)."""
    d = _dict()
    rows = _merge_rows(raw_lines)
    prepared = []
    tot_raw = tot_mir = 0
    for top, size, words in rows:
        words = _drop_marks(_merge_visual(sorted(words, key=lambda w: w.x0)))
        toks = [w.text for w in words if textfix.ARABIC_RE.search(w.text)]
        raw = textfix.orientation_score(toks, d, mirrored=False)
        mir = textfix.orientation_score(toks, d, mirrored=True)
        tot_raw += raw
        tot_mir += mir
        prepared.append((words, raw, mir))
    page_mirrored = tot_mir > tot_raw
    lines = []
    for words, raw, mir in prepared:
        if not words:
            continue
        if raw == 0 and mir == 0:
            mirrored = page_mirrored
        else:
            mirrored = mir > raw
        if mirrored:
            ordered = sorted(words, key=lambda w: -w.x1)
            for w in ordered:
                w.text = textfix.unmirror_token(w.text)
        else:
            ordered = sorted(words, key=lambda w: w.x0)
        for w in ordered:
            w.text = textfix.fix_word(w.text, d or None)
        lines.append(Line(ordered, page_no, mirrored))
    lines.sort(key=lambda l: l.top)
    return lines


# ---------------------------------------------------------------- mode a
_BBOX_LINE = re.compile(r"<line ([^>]*)>(.*?)</line>", re.S)
_BBOX_WORD = re.compile(r"<word ([^>]*)>(.*?)</word>", re.S)
_ATTR = re.compile(r'(\w+)="([^"]*)"')


def _attrs(s):
    return {k: v for k, v in _ATTR.findall(s)}


def _bbox_pages(pdf_path, first, last):
    out = _run(["pdftotext", "-bbox-layout", "-q", "-f", str(first), "-l", str(last),
                pdf_path, "-"])
    pages = []
    for i, pm in enumerate(re.finditer(r"<page ([^>]*)>(.*?)</page>", out, re.S)):
        pa = _attrs(pm.group(1))
        raw = []
        for lm in _BBOX_LINE.finditer(pm.group(2)):
            words = []
            for wm in _BBOX_WORD.finditer(lm.group(2)):
                wa = _attrs(wm.group(1))
                txt = textfix.clean(html.unescape(re.sub(r"<[^>]+>", "", wm.group(2))))
                if not txt:
                    continue
                words.append(Word(txt,
                                  float(wa.get("xMin", 0)), float(wa.get("xMax", 0)),
                                  float(wa.get("yMin", 0)), float(wa.get("yMax", 0)),
                                  float(wa.get("yMax", 0)) - float(wa.get("yMin", 0))))
            if words:
                raw.append(words)
        pages.append((first + i, float(pa.get("width", 0)), float(pa.get("height", 0)),
                      _assemble_page(raw, first + i)))
    return pages


# ---------------------------------------------------------------- mode b
_XML_PAGE = re.compile(r"<page ([^>]*)>(.*?)</page>", re.S)
_XML_FONT = re.compile(r'<fontspec id="(\d+)" size="([\d.]+)"[^>]*family="([^"]*)"')
_XML_TEXT = re.compile(r"<text ([^>]*)>(.*?)</text>", re.S)


def _xml_pages(pdf_path, first, last):
    out = _run(["pdftohtml", "-xml", "-i", "-q", "-f", str(first), "-l", str(last),
                pdf_path, "-"])
    fonts = {m.group(1): float(m.group(2)) for m in _XML_FONT.finditer(out)}
    pages = []
    for i, pm in enumerate(_XML_PAGE.finditer(out)):
        pa = _attrs(pm.group(1))
        items = []
        for tm in _XML_TEXT.finditer(pm.group(2)):
            ta = _attrs(tm.group(1))
            txt = textfix.clean(html.unescape(re.sub(r"<[^>]+>", "", tm.group(2))))
            if not txt:
                continue
            left = float(ta.get("left", 0))
            top = float(ta.get("top", 0))
            items.append(Word(txt, left, left + float(ta.get("width", 0)),
                              top, top + float(ta.get("height", 0)),
                              fonts.get(ta.get("font", ""), float(ta.get("height", 10)))))
        items.sort(key=lambda w: (round(w.top / 4.0), w.x0))
        raw = []
        cur = []
        for w in items:
            if cur and abs(w.top - cur[-1].top) > 5:
                raw.append(cur)
                cur = []
            cur.append(w)
        if cur:
            raw.append(cur)
        pages.append((first + i, float(pa.get("width", 0)), float(pa.get("height", 0)),
                      _assemble_page(raw, first + i)))
    return pages


# ---------------------------------------------------------------- mode c
def _layout_pages(pdf_path, first, last):
    out = _run(["pdftotext", "-layout", "-q", "-f", str(first), "-l", str(last),
                pdf_path, "-"])
    d = _dict()
    pages = []
    chunks = out.split("\f")
    for i, chunk in enumerate(chunks):
        no = first + i
        if no > last:
            break
        raw = []
        for raw_line in chunk.splitlines():
            t = textfix.clean(raw_line)
            if not t:
                continue
            lead = len(raw_line) - len(raw_line.lstrip(" "))
            words = []
            pos = 0
            for piece in re.split(r"(\s{2,})", t):
                if not piece:
                    continue
                if not piece.strip():
                    pos += len(piece)
                    continue
                x = lead + pos
                for w in piece.split(" "):
                    if w:
                        words.append(Word(w, float(x), float(x + len(w)), 0.0, 0.0, 0.0))
                        x += len(w) + 1
                pos += len(piece)
            if words:
                raw.append(words)
        lines = []
        tot_raw = tot_mir = 0
        scored = []
        for words in raw:
            toks = [w.text for w in words]
            r = textfix.orientation_score(toks, d, mirrored=False)
            m = textfix.orientation_score(toks, d, mirrored=True)
            tot_raw += r
            tot_mir += m
            scored.append((words, r, m))
        page_mirrored = tot_mir > tot_raw
        for k, (words, r, m) in enumerate(scored):
            mirrored = page_mirrored if (r == 0 and m == 0) else (m > r)
            if mirrored:
                words = [Word(textfix.unmirror_token(w.text), w.x0, w.x1, 0.0, 0.0, 0.0)
                         for w in reversed(words)]
            for w in words:
                w.text = textfix.fix_word(w.text, d or None)
            ln = Line(words, no, mirrored)
            ln.top = float(k * 100)
            ln.bottom = ln.top + 10
            ln.size = 11.0
            lines.append(ln)
        pages.append((no, 0.0, 0.0, lines))
    return pages


def read_pdf(pdf_path, max_pages=None):
    """Return (pages, mode) where pages is [(no, width, height, [Line])]."""
    total = page_count(pdf_path)
    if total == 0:
        return [], "empty"
    last = total if not max_pages else min(total, max_pages)
    pages = []
    for fn, mode in ((_bbox_pages, "bbox"), (_xml_pages, "xml"), (_layout_pages, "layout")):
        pages = fn(pdf_path, 1, last)
        words = sum(len(l.words) for _, _, _, lines in pages for l in lines)
        if words >= 5:
            return pages, mode
    return pages, "none"


def has_text_layer(pdf_path, sample_pages=3):
    pages, mode = read_pdf(pdf_path, max_pages=sample_pages)
    words = sum(len(l.words) for _, _, _, lines in pages for l in lines)
    return words >= 10, mode, pages
