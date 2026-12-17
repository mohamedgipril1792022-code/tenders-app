# -*- coding: utf-8 -*-
"""OCR for scanned pages and phone photos.

Google Cloud Vision (DOCUMENT_TEXT_DETECTION) is the primary engine when a key
is configured; Tesseract with the Arabic model is the fallback, and the
fallback is automatic when the Vision quota for the month is used up.

Both engines hand back words in reading order, so nothing here needs the
mirroring pass that text-layer PDFs need.
"""
import base64
import json
import os
import re
import subprocess
import tempfile
import urllib.request
from datetime import datetime

from . import textfix
from .poppler import Line, Word

VISION_URL = "https://vision.googleapis.com/v1/images:annotate"
MONTHLY_CAP = int(os.environ.get("VISION_MONTHLY_CAP", "900"))
USAGE_FILE = os.environ.get("VISION_USAGE_FILE",
                            os.path.join(tempfile.gettempdir(), "vision_usage.json"))


# ------------------------------------------------------------------ quota
def _usage():
    try:
        with open(USAGE_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def _bump_usage(n=1):
    u = _usage()
    month = datetime.utcnow().strftime("%Y-%m")
    u[month] = int(u.get(month, 0)) + n
    try:
        with open(USAGE_FILE, "w", encoding="utf-8") as fh:
            json.dump(u, fh)
    except Exception:
        pass
    return u[month]


def vision_left():
    u = _usage()
    month = datetime.utcnow().strftime("%Y-%m")
    return max(0, MONTHLY_CAP - int(u.get(month, 0)))


def vision_key():
    return os.environ.get("GOOGLE_VISION_KEY", "").strip()


# ------------------------------------------------------------------ images
def pdf_page_images(pdf_path, dpi=300, first=None, last=None):
    """Render PDF pages to PNG files; returns [(page_no, path)]."""
    out = []
    tmpdir = tempfile.mkdtemp(prefix="ocr-")
    cmd = ["pdftoppm", "-r", str(dpi), "-png"]
    if first:
        cmd += ["-f", str(first)]
    if last:
        cmd += ["-l", str(last)]
    cmd += [pdf_path, os.path.join(tmpdir, "page")]
    subprocess.run(cmd, capture_output=True, text=True)
    for name in sorted(os.listdir(tmpdir)):
        m = re.search(r"(\d+)\.png$", name)
        if not m:
            continue
        path = os.path.join(tmpdir, name)
        if os.environ.get("OCR_PREPROCESS", "0") != "0":
            try:
                from preprocess import preprocess
                path, _info = preprocess(path)
            except Exception:
                pass
        out.append((int(m.group(1)), path))
    return out


def _words_from_paragraph(block_par):
    """Flatten a Vision paragraph into words with boxes."""
    words = []
    for w in block_par.get("words", []):
        text = "".join(s.get("text", "") for s in w.get("symbols", []))
        if not text.strip():
            continue
        box = w.get("boundingBox", {})
        verts = box.get("vertices", []) or box.get("normalizedVertices", [])
        xs = [v.get("x", 0) for v in verts] or [0]
        ys = [v.get("y", 0) for v in verts] or [0]
        words.append(Word(text, float(min(xs)), float(max(xs)),
                          float(min(ys)), float(max(ys)), float(max(ys) - min(ys))))
    return words


def _vision_page(image_path):
    key = vision_key()
    if not key or vision_left() <= 0:
        return None
    with open(image_path, "rb") as fh:
        content = base64.b64encode(fh.read()).decode("ascii")
    body = {
        "requests": [{
            "image": {"content": content},
            "features": [{"type": "DOCUMENT_TEXT_DETECTION"}],
            "imageContext": {"languageHints": ["ar", "en"]},
        }]
    }
    req = urllib.request.Request(
        VISION_URL + "?key=" + key,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as exc:                      # network / auth / quota
        return {"error": str(exc)}
    _bump_usage(1)
    if "error" in data:
        return {"error": data["error"].get("message", "vision error")}
    resp = (data.get("responses") or [{}])[0]
    if "error" in resp:
        return {"error": resp["error"].get("message", "vision error")}
    full = resp.get("fullTextAnnotation", {})
    rows = []
    for page in full.get("pages", []):
        for block in page.get("blocks", []):
            for par in block.get("paragraphs", []):
                words = _words_from_paragraph(par)
                if words:
                    rows.append(words)
    return {"rows": rows}


def _tesseract_page(image_path, lang=None):
    lang = lang or os.environ.get("OCR_LANGS", "ara+eng")
    p = subprocess.run(["tesseract", image_path, "stdout", "-l", lang, "--psm", "6", "tsv"],
                       capture_output=True, text=True)
    if p.returncode != 0 or "level\tpage_num" not in p.stdout:
        p = subprocess.run(["tesseract", image_path, "stdout", "-l", "ara", "--psm", "6", "tsv"],
                           capture_output=True, text=True)
    rows = {}
    lines = p.stdout.splitlines()
    for line in lines[1:]:
        parts = line.split("\t")
        if len(parts) < 12:
            continue
        try:
            level = int(parts[0])
            if level != 5:
                continue
            left, top, width, height = (int(parts[6]), int(parts[7]),
                                        int(parts[8]), int(parts[9]))
            conf = float(parts[10])
            text = parts[11].strip()
        except ValueError:
            continue
        if not text or conf < 30:
            continue
        key = (parts[2], parts[3], parts[4])
        rows.setdefault(key, []).append(
            Word(text, float(left), float(left + width), float(top),
                 float(top + height), float(height), conf))
    return {"rows": list(rows.values())}


def ocr_image_rows(image_path, engine="auto"):
    """OCR one image file into rows of words (reading order).

    Order: Windows built-in OCR (free, local, best on Arabic scans), then
    Google Vision when a key is configured and the month is not used up, then
    Tesseract as the last resort.
    """
    want = (engine or os.environ.get("OCR_ENGINE", "auto")).lower()
    if want in ("auto", "win", "windows"):
        try:
            from . import ocr_win
            rows = ocr_win.ocr_image_rows(image_path)
            if rows:
                return rows, "windows"
        except Exception:
            pass
        if want in ("win", "windows"):
            return [], "windows-failed"
    if want in ("auto", "vision") and vision_key() and vision_left() > 0:
        res = _vision_page(image_path)
        if res and "rows" in res:
            return res["rows"], "vision"
        if want == "vision":
            return [], "vision-failed"
    res = _tesseract_page(image_path)
    return res["rows"], "tesseract"


DIGITS_RE = re.compile(r"^[\d\u0660-\u0669/\.\-:]+$")
LATIN_RE = re.compile(r"^[A-Za-z]{1,8}[.,]?$")


def _clean_token(w, keep_numbers=True):
    """Blank what the engine itself is unsure about, so nothing is invented."""
    t = w.text
    if t and set(t) <= set("|\u00a6_\u2014-"):
        return ""
    if DIGITS_RE.match(t):
        if not keep_numbers or w.conf < 78:
            return textfix.BLANK
        return t
    if LATIN_RE.match(t):
        return textfix.BLANK
    if w.conf < 35 and len(t) <= 2:
        return textfix.BLANK
    return t


def _scale_rows(rows, w_px, h_px, w_pt=595.0, h_pt=842.0):
    """Tesseract reports pixels; the layout code works in PDF points."""
    if not w_px or not h_px:
        return rows
    sx = w_pt / float(w_px)
    sy = h_pt / float(h_px)
    for words in rows:
        for w in words:
            w.x0 *= sx
            w.x1 *= sx
            w.top *= sy
            w.bottom *= sy
            w.size *= sy
    return rows


def _rows_to_lines(rows, page_no, d, keep_numbers=True):
    out = []
    for words in rows:
        # both engines emit words in reading order already; do not re-sort
        for w in words:
            w.text = _clean_token(w, keep_numbers)
            if w.text != textfix.BLANK:
                w.text = textfix.fix_word(textfix.clean(w.text), d or None)
        words = [w for w in words if w.text.strip()]
        if not words:
            continue
        if not any(textfix.LETTER_RE.search(w.text) for w in words):
            continue          # page numbers, scanner noise, watermark
        line = Line(words, page_no, False)
        line.rtl = True
        out.append(line)
    out.sort(key=lambda l: (l.top, -l.x1))
    return out


def ocr_pdf(pdf_path, dpi=300, engine="auto"):
    """OCR every page of a PDF; returns the same structure poppler.read_pdf gives."""
    d = textfix.load_dict()
    pages = []
    for page_no, path in pdf_page_images(pdf_path, dpi=dpi):
        rows, used = ocr_image_rows(path, engine=engine)
        w_px = h_px = 0
        try:
            from PIL import Image
            with Image.open(path) as im:
                w_px, h_px = im.size
        except Exception:
            pass
        rows = _scale_rows(rows, w_px, h_px)
        pages.append((page_no, 595.0, 842.0, _rows_to_lines(rows, page_no, d)))
    return pages


def ocr_image_file(image_path, engine="auto"):
    d = textfix.load_dict()
    if os.environ.get("OCR_PREPROCESS", "0") != "0":
        try:
            from preprocess import preprocess
            image_path, _info = preprocess(image_path)
        except Exception:
            pass
    rows, used = ocr_image_rows(image_path, engine=engine)
    w_px = h_px = 0
    try:
        from PIL import Image
        with Image.open(image_path) as im:
            w_px, h_px = im.size
    except Exception:
        pass
    rows = _scale_rows(rows, w_px, h_px)
    return [(1, 595.0, 842.0, _rows_to_lines(rows, 1, d))], used
