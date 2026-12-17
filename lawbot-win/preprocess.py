# -*- coding: utf-8 -*-
"""Page clean-up before OCR: contrast, skew and resolution.

Arabic scans from a phone or an office scanner are usually a couple of degrees
off vertical and a bit grey. Fixing that before OCR is worth several points of
accuracy on Arabic text.
"""
import os

from PIL import Image, ImageFilter, ImageOps


def _to_gray(im):
    if im.mode != "L":
        im = im.convert("L")
    return im


def estimate_skew(im, max_angle=4.0, step=0.4):
    """Return the rotation (degrees) that makes text lines most horizontal."""
    small = im.copy()
    small.thumbnail((520, 520))
    small = ImageOps.autocontrast(small)
    best_angle, best_score = 0.0, -1.0
    angle = -max_angle
    while angle <= max_angle + 1e-6:
        rotated = small.rotate(angle, resample=Image.BILINEAR, fillcolor=255)
        hist = rotated.histogram()
        dark = sum(hist[:128])
        if dark == 0:
            angle += step
            continue
        # variance of dark pixels per row: sharp text lines give a peaky profile
        px = rotated.load()
        w, h = rotated.size
        rows = []
        for y in range(0, h, 3):
            c = 0
            for x in range(0, w, 3):
                if px[x, y] < 140:
                    c += 1
            rows.append(c)
        mean = sum(rows) / float(len(rows) or 1)
        score = sum((r - mean) ** 2 for r in rows) / float(len(rows) or 1)
        if score > best_score:
            best_score, best_angle = score, angle
        angle += step
    return best_angle


def preprocess(path, out_path=None, target_dpi=300, do_deskew=True, do_contrast=True):
    """Clean one page image and write it back (PNG)."""
    im = Image.open(path)
    im = ImageOps.exif_transpose(im)
    gray = _to_gray(im)

    # raise resolution to at least 300 dpi equivalent for a A4 page
    w, h = gray.size
    if w < 2200:
        scale = 2200.0 / float(w)
        gray = gray.resize((int(w * scale), int(h * scale)), Image.LANCZOS)

    angle = 0.0
    if do_deskew:
        angle = estimate_skew(gray)
        if abs(angle) >= 0.3:
            gray = gray.rotate(angle, resample=Image.BICUBIC, fillcolor=255)

    if do_contrast:
        gray = ImageOps.autocontrast(gray, cutoff=1)
        # no median filter: it blurs thin Arabic strokes and costs accuracy

    out_path = out_path or (os.path.splitext(path)[0] + "-clean.png")
    gray.save(out_path)
    return out_path, {"angle": round(angle, 2), "size": gray.size}
