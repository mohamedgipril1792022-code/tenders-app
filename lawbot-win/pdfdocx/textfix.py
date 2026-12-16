# -*- coding: utf-8 -*-
"""Normalisation of Arabic text pulled out of PDFs.

The problems this fixes, seen in real court PDFs:

1. Bidi control characters (RLE/LRE/PDF/RLM/LRM) leaking into the text.
2. Arabic presentation forms (U+FB50..U+FEFF) instead of base letters.
3. The lam-alef ligature being emitted as (alef, lam) instead of (lam, alef),
   which turns  الإدارية  into  اإلدارية  and  للاستثمار  into  لالستثمار .
4. Tanween written before the lam instead of after the alef: شكاًل instead of شكلاً .
5. Line-order problems: some PDFs hand back words in visual order with the
   letters reversed inside each word (poppler does this in bbox/xml mode).
"""
import os
import re
import unicodedata

ARABIC = "\u0600-\u06FF"
ARABIC_RE = re.compile("[" + ARABIC + "]")
LETTER_RE = re.compile("[\u0621-\u064a\ufb50-\ufefc]")
BLANK = "\u2026\u2026\u2026"
MARKS_ONLY_RE = re.compile("^[\u064b-\u065f\u0670\u0640\\s]+$")
BIDI_CTRL = dict.fromkeys(
    map(ord, "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff"),
    None,
)
TATWEEL = "\u0640"
MARKS = "\u064b-\u065f\u0670"

# Words that are frequent in Arabic legal text, used to decide whether a run of
# text came back in logical order or mirrored (visual) order.
FREQ = set(
    """في من على إلى الى أن ان إن التي الذي هذا هذه ذلك تلك عن مع بعد قبل ضد بين
    لا ما كما أو او ثم قد كان كانت يكون لم لن هو هي هم أنه انه أنها انها حيث
    المحكمة محكمة القضاء الدولة قضايا الحكم حكم قرار القرار الدعوى دعوى الطعن طعن
    المدعي المدعى عليه المدعى عليهما الجهة الإدارية الإدارى الادارية الوزير رئيس
    بتاريخ المادة القانون قضائية لسنة رقم عدد الدائرة الإدارية الإدارى
    المذكورة المذكور السيد الأستاذ المستشار المادة نص بالمادة وفي وفى وقد وكان
    عليه السلام الله الرحمن الرحيم بسم""".split()
)


def clean(s: str) -> str:
    """Strip bidi controls, normalise compatibility forms, collapse spaces."""
    if not s:
        return ""
    s = s.translate(BIDI_CTRL)
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("\u00a0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


# --- unambiguous repairs -------------------------------------------------
# (alef)(hamza-alef)(lam)  ->  (alef)(lam)(hamza-alef)
_SAFE = [
    (re.compile(r"ا([إأآ])ل"), lambda m: "ال" + m.group(1)),
    # alef + tanween + lam -> lam + alef + tanween   (شكاًل -> شكلاً)
    (re.compile(r"ا([ًٌٍ])(ل)"), lambda m: m.group(2) + "ا" + m.group(1)),
    # alef + lam + tanween -> lam + tanween + alef   (أوالً -> أولاً)
    (re.compile(r"ا(ل)([ًٌٍ])"), lambda m: m.group(1) + m.group(2) + "ا"),
]
# a word may not begin with two alefs: االستئناف -> الاستئناف
_DOUBLE_ALEF = re.compile(r"(?<![%s])اا(ل)" % ARABIC)


def fix_word(w: str, dictset=None) -> str:
    if not ARABIC_RE.search(w):
        return w
    w = w.replace(TATWEEL, "")
    for rx, fn in _SAFE:
        w = rx.sub(fn, w)
    w = _DOUBLE_ALEF.sub(lambda m: "الا", w)
    if dictset is not None and bare(w) not in dictset:
        cand = _repair_with_dict(bare(w), dictset)
        if cand:
            w = cand
    return w


# --- dictionary assisted repair of the ambiguous lam/alef swap -----------
def _variants(w: str):
    """Small set of candidate repairs for lam/alef ordering."""
    out = []
    n = len(w)
    for i in range(n - 1):
        a, b = w[i], w[i + 1]
        if (a == "ا" and b == "ل") or (a == "ل" and b == "ا"):
            out.append(w[:i] + b + a + w[i + 2:])
    # alef + mark + lam  <->  lam + alef + mark
    for i in range(n - 2):
        if w[i] == "ا" and w[i + 2] == "ل" and re.match("[" + MARKS + "]", w[i + 1]):
            out.append(w[:i] + "ل" + "ا" + w[i + 1] + w[i + 3:])
    return out


PREFIXES = ("", "ال", "وال", "بال", "كال", "فال", "لل", "ولل", "بالل", "فالل")


SUFFIXES = ("", "ات", "ين", "ون", "ان", "ها", "هم", "هما", "كم", "نا", "ية", "ة", "ي", "ه", "ت", "وا", "تا")


def _plausible(w: str, dictset) -> bool:
    """Is this a believable Arabic word? Stems and inflections count."""
    if not w:
        return False
    if w in dictset:
        return True
    for suf in SUFFIXES:
        if suf and w.endswith(suf):
            stem = w[: -len(suf)]
            if len(stem) >= 3 and stem in dictset:
                return True
            if suf == "ات" and (stem + "ة") in dictset:
                return True
            if suf == "ات" and (stem + "ه") in dictset:
                return True
    for pre in ("ال", "وال", "بال", "كال", "فال", "لل", "ولل"):
        if w.startswith(pre) and len(w) > len(pre) + 2:
            rest = w[len(pre):]
            if rest in dictset or _plausible(rest, dictset):
                return True
    return False


def _in_dict(w: str, dictset) -> bool:
    if w in dictset:
        return True
    for p in ("ال", "وال", "بال", "كال", "فال", "لل"):
        if w.startswith(p) and len(w) > len(p) + 1 and w[len(p):] in dictset:
            return True
    return False


def _repair_with_dict(w: str, dictset):
    if _plausible(w, dictset):
        return None
    for cand in _variants(w):
        if _plausible(cand, dictset):
            return cand
    return None


_DICT_CACHE = {}


def load_dict(path: str = None):
    """Build a set of Arabic words from a hunspell .dic file (cached)."""
    if path in _DICT_CACHE:
        return _DICT_CACHE[path]
    if path is None:
        path = os.path.join(os.path.dirname(__file__), "ar.dic")
    if not os.path.exists(path):
        return None
    words = set()
    with open(path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "/" == line[:1]:
                continue
            w = line.split("/")[0].strip()
            if len(w) < 2 or not ARABIC_RE.search(w):
                continue
            if any(c in w for c in "()[]{},.;:"):
                continue
            words.add(w)
    _DICT_CACHE[path] = words or None
    return words or None


# --- order detection ------------------------------------------------------
WEIGHT_COMMON = 4


def _dict_hits(words, d):
    """Letters of these words that are real Arabic words.

    Common legal/functional words count extra, so a short word that is valid
    in both readings (من / نم) still resolves to the usual one.
    """
    score = 0
    for w in words:
        core = w.strip(".,:;()[]{}<>\"'\u060c")
        core = bare(core)
        if len(core) < 2 or not ARABIC_RE.search(core):
            continue
        if _in_dict(core, d):
            score += len(core) * (WEIGHT_COMMON if core in FREQ else 1)
    return score


def orientation_score(words, d, mirrored=False) -> int:
    """How many letters of these words are real Arabic words in that reading."""
    if mirrored:
        words = [unmirror_token(w) for w in words]
    return _dict_hits(words, d)


def looks_mirrored(words, d=None) -> bool:
    """True when the words come back with their letters reversed."""
    if d is None:
        d = load_dict() or set()
    if not d:
        raw = sum(1 for w in words if w in FREQ)
        mir = sum(1 for w in words if w[::-1] in FREQ)
        return mir > raw
    raw = _dict_hits(words, d)
    mir = _dict_hits([unmirror_token(w) for w in words], d)
    return mir > raw


MIRROR = {"(": ")", ")": "(", "[": "]", "]": "[", "{": "}", "}": "{",
          "<": ">", ">": "<", "«": "»", "»": "«"}


def _is_mark(ch):
    return bool(re.match("[" + MARKS + "]", ch))


def unmirror_token(t: str) -> str:
    """Turn one visual-order token into logical order.

    Combining marks stay attached to the letter they decorate, so a shadda or
    a hamza does not slide onto the wrong letter when the word is reversed.
    """
    if not t:
        return t
    if not LETTER_RE.search(t):
        # digits, punctuation, dates: bidi keeps these runs in reading order
        if len(t) == 1 and t in MIRROR:
            return MIRROR[t]
        return t
    clusters = []
    for ch in t:
        if _is_mark(ch) and clusters:
            clusters[-1] += ch
        else:
            clusters.append(ch)
    out = "".join(reversed(clusters))
    return "".join(MIRROR.get(c, c) if c in MIRROR else c for c in out)


def bare(w: str) -> str:
    """Word without tatweel or diacritics, for dictionary lookups."""
    return re.sub("[" + MARKS + "]", "", w.replace(TATWEEL, ""))


def suspicious(text: str):
    """Tokens that still look damaged, for the quality report."""
    bad = []
    for w in re.findall(r"[%s]+" % ARABIC, text):
        if re.search(r"ا[إأآ]ل|اا|ا[ًٌٍ]ل", w):
            bad.append(w)
    return bad
