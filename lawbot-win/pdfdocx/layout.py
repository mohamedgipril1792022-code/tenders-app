# -*- coding: utf-8 -*-
"""Turn positioned lines into paragraphs and tables."""
import statistics

from . import textfix

LETTER_RE = __import__("re").compile("[\u0621-\u064a]")


class Block:
    def __init__(self, kind, **kw):
        self.kind = kind          # "p" or "table"
        self.text = kw.get("text", "")
        self.lines = kw.get("lines", [])
        self.rows = kw.get("rows", [])
        self.size = kw.get("size", 0.0)
        self.align = kw.get("align", "right")
        self.heading = kw.get("heading", False)
        self.page = kw.get("page", 1)

    def __repr__(self):
        if self.kind == "table":
            return "Table(%dx%d)" % (len(self.rows), max((len(r) for r in self.rows), default=0))
        return "P(%r)" % self.text[:40]


def _cell_groups(line):
    """Group a line's words into cells, keeping the reading order it came in."""
    words = list(line.words)
    if not words:
        return []
    size = line.size or 11.0
    gap_min = max(0.6 * size, 6.0)
    groups = [[words[0]]]
    for prev, w in zip(words, words[1:]):
        gap = max(w.x0, prev.x0) - min(w.x1, prev.x1)
        if gap >= gap_min:
            groups.append([w])
        else:
            groups[-1].append(w)
    out = [{"text": " ".join(x.text for x in g),
            "x0": min(x.x0 for x in g),
            "x1": max(x.x1 for x in g)} for g in groups]
    if not getattr(line, "rtl", False):
        out.reverse()
    return out


def _cells(line, page_width):
    return [c["text"] for c in _cell_groups(line)]


def _looks_tabular(lines, page_width):
    """True when these lines line up as a table: at least three rows that all
    split into the same number of cells (two or more)."""
    if len(lines) < 3:
        return False
    counts = [len(_cells(ln, page_width)) for ln in lines]
    counts = [c for c in counts if c >= 2]
    if len(counts) < 3:
        return False
    best = max(set(counts), key=counts.count)
    return counts.count(best) >= max(3, len(lines) - 1)


def _rows_from(lines, page_width):
    """Build table rows, aligning cells into columns by position."""
    rows = []
    starts = []
    for ln in lines:
        row = _cell_groups(ln)
        if not row:
            continue
        rows.append(row)
        starts.extend(c["x0"] for c in row)
    if not rows:
        return []
    starts = sorted(set(round(s, 1) for s in starts))
    tol = max(12.0, 0.03 * (page_width or 500))
    cols = []
    for s in starts:
        if not cols or s - cols[-1][-1] > tol:
            cols.append([s])
        else:
            cols[-1].append(s)
    centers = [sum(c) / len(c) for c in cols]

    def col_of(x):
        return min(range(len(centers)), key=lambda i: abs(centers[i] - x))

    out = []
    for row in rows:
        cells = [""] * len(centers)
        for c in row:
            i = col_of(c["x0"])
            cells[i] = (cells[i] + " " + c["text"]).strip()
        out.append(cells)
    if out:
        keep = [i for i in range(len(out[0])) if any(r[i].strip() for r in out)]
        out = [[r[i] for i in keep] for r in out]
    # right-to-left reading: first cell is the rightmost column
    if lines and getattr(lines[0], "rtl", False):
        out = [list(reversed(r)) for r in out]
    return out


def _solid_table(rows):
    """A real table fills the same columns in several rows; OCR noise does not."""
    if not rows or max(len(r) for r in rows) < 2:
        return False
    ncols = max(len(r) for r in rows)
    filled = [sum(1 for r in rows if i < len(r) and r[i].strip()) for i in range(ncols)]
    good_cols = sum(1 for f in filled if f >= 3)
    good_rows = sum(1 for r in rows if sum(1 for c in r if c.strip()) >= 2)
    return good_cols >= 2 and good_rows >= 3


def build_blocks(lines, page_width=595.0, page_height=842.0, page=1, detect_tables=True):
    """Group one page's lines into paragraph and table blocks."""
    if not lines:
        return []
    lines = [l for l in lines if LETTER_RE.search(l.text) or any(c.isdigit() for c in l.text)]
    if not lines:
        return []
    sizes = [l.size for l in lines if l.size]
    body = statistics.median(sizes) if sizes else 11.0
    block_left = min(l.x0 for l in lines)
    block_right = max(l.x1 for l in lines)
    block_width = max(block_right - block_left, 1.0)
    blocks = []

    i = 0
    n = len(lines)
    while i < n:
        j = i
        run = []
        while j < n and len(_cells(lines[j], page_width)) >= 2:
            run.append(lines[j])
            j += 1
        if detect_tables and len(run) >= 2 and _looks_tabular(run, page_width):
            rows = _rows_from(run, page_width)
            if rows and _solid_table(rows):
                blocks.append(Block("table", rows=rows, size=body, page=page))
                i = j
                continue

        para = [lines[i]]
        j = i + 1
        while j < n:
            prev, cur = lines[j - 1], lines[j]
            if len(_cells(cur, page_width)) >= 2:
                break
            if _centered(cur, block_left, block_right) or _centered(prev, block_left, block_right):
                break
            prev_ratio = (prev.x1 - prev.x0) / block_width
            if prev_ratio < 0.72:
                break
            gap = cur.top - prev.bottom
            if gap > 0.8 * max(prev.size, body):
                break
            if prev.size and cur.size and abs(cur.size - prev.size) > 0.12 * max(prev.size, cur.size):
                break
            if abs(cur.x0 - para[0].x0) > 1.4 * body:
                break
            para.append(cur)
            j += 1
        text = " ".join(l.text.strip() for l in para)
        size = max(l.size for l in para) or body
        heading = size >= 1.18 * body and len(text) < 120
        align = "right"
        if len(para) == 1 and _centered(para[0], block_left, block_right):
            align = "center"
        blocks.append(Block("p", text=text, lines=para, size=size,
                            align=align, heading=heading, page=page))
        i = j
    return blocks


def _centered(line, block_left, block_right):
    mid = (block_left + block_right) / 2.0
    center = (line.x0 + line.x1) / 2.0
    width = line.x1 - line.x0
    return abs(center - mid) < 0.08 * (block_right - block_left) and width < 0.8 * (block_right - block_left)


def join_paragraphs(blocks, page_width):
    """Glue a paragraph that continues at the top of the next page."""
    out = []
    for b in blocks:
        if (out and b.kind == "p" and out[-1].kind == "p" and out[-1].page != b.page
                and out[-1].align == b.align == "right"
                and not out[-1].text.rstrip().endswith((".", ":", "؟", "!", "”", '"'))
                and not b.heading and not out[-1].heading):
            out[-1].text = out[-1].text.rstrip() + " " + b.text.lstrip()
            continue
        out.append(b)
    return out
