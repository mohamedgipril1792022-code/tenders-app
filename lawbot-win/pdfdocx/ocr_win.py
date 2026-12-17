# -*- coding: utf-8 -*-
"""Windows built-in OCR (Windows.Media.Ocr) through the winrt projection.

Free, local, no key, and usually better than Tesseract on Arabic scans because
it uses the same engine as the Photos/Edge "extract text" feature. It needs the
Arabic OCR language pack installed on the machine:

    Settings -> Time & language -> Language & region -> Arabic ->
    Language options -> Optional language features -> Optical character
    recognition (install)

Everything here fails soft: if the package or the Arabic engine is missing we
return None and the caller falls back to Vision, then Tesseract.
"""
import asyncio
import os

from .poppler import Word

_CACHE = {}


def _imports():
    if "mods" in _CACHE:
        return _CACHE["mods"]
    try:
        from winrt.windows.globalization import Language
        from winrt.windows.graphics.imaging import BitmapDecoder
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage import FileAccessMode, StorageFile
        _CACHE["mods"] = (Language, BitmapDecoder, OcrEngine, FileAccessMode, StorageFile)
    except Exception:
        _CACHE["mods"] = None
    return _CACHE["mods"]


def engine_info(lang="ar"):
    """(available, message) for the UI status line."""
    mods = _imports()
    if mods is None:
        return False, "قارئ ويندوز مش متاح على النظام ده (لازم ويندوز ١٠/١١)"
    Language, _BitmapDecoder, OcrEngine, _fa, _sf = mods
    try:
        eng = OcrEngine.try_create_from_language(Language(lang))
    except Exception as exc:
        return False, "خطأ في قارئ ويندوز: %s" % exc
    if eng is None:
        return False, ("حزمة OCR العربي مش مثبتة — Settings ← Time & language ← "
                       "Language ← Arabic ← Optional features ← OCR")
    return True, "قارئ ويندوز جاهز (عربي)"


async def _recognize(path, lang):
    Language, BitmapDecoder, OcrEngine, FileAccessMode, StorageFile = _imports()
    engine = OcrEngine.try_create_from_language(Language(lang))
    if engine is None:
        return None
    file = await StorageFile.get_file_from_path_async(os.path.abspath(path))
    stream = await file.open_async(FileAccessMode.READ)
    decoder = await BitmapDecoder.create_async(stream)
    bitmap = await decoder.get_software_bitmap_async()
    result = await engine.recognize_async(bitmap)
    rows = []
    for line in result.lines:
        words = []
        for w in line.words:
            r = w.bounding_rect
            words.append(Word(w.text, float(r.x), float(r.x + r.width),
                              float(r.y), float(r.y + r.height), float(r.height), 95.0))
        if words:
            words.sort(key=lambda x: x.x0)
            rows.append(words)
    return rows


def ocr_image_rows(image_path, lang=None):
    """Rows of words, or None when this engine cannot run here."""
    if _imports() is None:
        return None
    lang = lang or os.environ.get("WINDOWS_OCR_LANG", "ar")
    try:
        return asyncio.run(_recognize(image_path, lang))
    except Exception:
        return None
