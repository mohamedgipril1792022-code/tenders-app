# -*- coding: utf-8 -*-
"""Short chat summary and a draft memo in the State Lawsuits style.

Nothing here invents a fact. Every field is either found in the text or left
as a dotted blank, and the review page lists what was left blank.
"""
import os
import re

from docx.shared import Pt

from pdfdocx import docx_writer

AR_DIGITS = "٠١٢٣٤٥٦٧٨٩"

COURT_RX = re.compile(r"(مجلس الدولة|محكمة القضاء الإداري|المحكمة الإدارية|المحكمة التأديبية|"
                      r"محكمة النقض|محكمة الاستئناف|المحكمة الابتدائية|محكمة الجنايات|"
                      r"المحكمة الدستورية العليا)[^\n]{0,40}")
CIRCUIT_RX = re.compile(r"(?:الدائرة|دائرة)\s*(?:ال)?[^\s،.]{2,15}")
CASE_RX = re.compile(r"(?:رقم|عدد|الدعوى رقم|الطعن رقم)\s*([٠-٩0-9]{1,6})\s*لسنة\s*([٠-٩0-9]{1,4})")
PLAINTIFF_RX = re.compile(r"(?:المدعي|المدعى|الطاعن|المعقب|المقامة من|المرفوعة من)\s*(?:من)?\s*"
                          r"(?:السيد|السيدة)?\s*[/:]?\s*([^\n،.]{3,70})")
DEFENDANT_RX = re.compile(r"(?:ضد|المدعى عليه|المطعون ضده|الخصم)\s*(?:السيد|السيدة)?\s*[/:]?\s*"
                          r"([^\n،.]{3,70})")
SUBJECT_RX = re.compile(r"(?:الموضوع|موضوع الدعوى|الطعن في)\s*[:]?\s*([^\n]{5,160})")
RULING_RX = re.compile(r"(?:فلهذه الأسباب|لهذه الأسباب|حكمت المحكمة|وعليه|لذلك)[\s\S]{0,900}")
DATE_RX = re.compile(r"(\d{1,2})\s*[/\-]\s*(\d{1,2})\s*[/\-]\s*(\d{4})")

BLANK = "……………"


def _first(rx, text, group=1, limit=70):
    m = rx.search(text)
    if not m:
        return ""
    val = m.group(group).strip(" :،-—")
    val = re.sub(r"\s+", " ", val)
    return val[:limit]


def extract_fields(text):
    case = CASE_RX.search(text)
    fields = {
        "court": _first(COURT_RX, text, 0, 60),
        "circuit": _first(CIRCUIT_RX, text, 0, 30),
        "case_no": case.group(1) if case else "",
        "case_year": case.group(2) if case else "",
        "plaintiff": _first(PLAINTIFF_RX, text),
        "defendant": _first(DEFENDANT_RX, text),
        "subject": _first(SUBJECT_RX, text, 1, 140),
        "date": DATE_RX.search(text).group(0) if DATE_RX.search(text) else "",
    }
    ruling = RULING_RX.search(text)
    fields["ruling"] = re.sub(r"\s+", " ", ruling.group(0))[:600] if ruling else ""
    return fields


def summary_lines(text, max_lines=5):
    """Five short lines for the chat: what the paper is and what it decided."""
    f = extract_fields(text)
    lines = []
    head = " ".join(x for x in [f["court"], f["circuit"]] if x) or "ورقة قضائية"
    case = ""
    if f["case_no"]:
        case = " — دعوى/طعن رقم %s لسنة %s" % (f["case_no"], f["case_year"])
    lines.append(head + case)
    if f["plaintiff"]:
        lines.append("المدعي/الطاعن: " + f["plaintiff"])
    if f["defendant"]:
        lines.append("ضد: " + f["defendant"])
    if f["subject"]:
        lines.append("الموضوع: " + f["subject"])
    if f["ruling"]:
        lines.append("المنطوق: " + f["ruling"][:180])
    else:
        body = re.sub(r"\s+", " ", text).strip()
        lines.append("أول السطور: " + body[:160])
    return lines[:max_lines]


def _para(doc, text, size=14.0, align="right", bold=False, space=6):
    return docx_writer.add_paragraph(doc, text, size=size, align=align,
                                     bold=bold, space_after=space)


def build_memo(text, out_path, source_name="", memo_kind="مذكرة بدفاع"):
    """Draft memo with visible blanks plus an internal review page."""
    f = extract_fields(text)
    doc = docx_writer.new_document()
    _para(doc, "بسم الله الرحمن الرحيم", 14, "center", True)
    _para(doc, "الجمهورية العربية المصرية", 13, "center")
    _para(doc, "هيئة قضايا الدولة", 15, "center", True)
    _para(doc, "الفرع: " + (BLANK if not f["court"] else "قضايا الدولة"), 12, "center")
    _para(doc, memo_kind, 18, "center", True, space=14)

    _para(doc, "مقدمة إلى: السيد الأستاذ المستشار/ رئيس هيئة قضايا الدولة", 13)
    _para(doc, "المحكمة: " + (f["court"] or BLANK), 13)
    _para(doc, "الدائرة: " + (f["circuit"] or BLANK), 13)
    case = BLANK
    if f["case_no"]:
        case = "%s لسنة %s قضائية" % (f["case_no"], f["case_year"])
    _para(doc, "رقم الدعوى/الطعن: " + case, 13)
    _para(doc, "المدعي: " + (f["plaintiff"] or BLANK), 13)
    _para(doc, "المدعى عليه: " + (f["defendant"] or BLANK), 13)
    _para(doc, "الموضوع: " + (f["subject"] or BLANK), 13, space=12)

    _para(doc, "أولًا: الوقائع", 15, bold=True)
    facts = re.sub(r"\s+", " ", text).strip()
    _para(doc, facts[:1200] if facts else BLANK, 13, align="justify")

    _para(doc, "ثانيًا: الدفوع", 15, bold=True)
    _para(doc, "١- " + BLANK + " (يُستكمل من واقع الدفاع المقدم في الدعوى)", 13)
    _para(doc, "٢- " + BLANK, 13)
    _para(doc, "٣- " + BLANK, 13)

    _para(doc, "ثالثًا: الطلبات", 15, bold=True)
    _para(doc, "نلتمس الحكم بقبول الدعوى شكلًا، وفي الموضوع: " + BLANK, 13)
    if f["ruling"]:
        _para(doc, "منطوق الحكم محل الطعن: " + f["ruling"], 13)

    _para(doc, "التاريخ: " + (f["date"] or BLANK), 13, space=18)
    _para(doc, "نائب الدولة", 13)
    _para(doc, "………………………………………", 13)
    _para(doc, "(الاسم والتوقيع)", 12)

    # ---- internal review page: never part of the court copy
    docx_writer.page_break(doc)
    _para(doc, "ورقة مراجعة داخلية — لا تُرفق بنسخة المحكمة", 14, "center", True)
    _para(doc, "المصدر: " + (source_name or BLANK), 12)
    missing = [k for k in ("court", "case_no", "plaintiff", "defendant", "subject", "date")
               if not f[k]]
    _para(doc, "حقول لم تُستخرج من الملف (تُركت نقاطًا):", 13, bold=True)
    _para(doc, ("، ".join(missing) if missing else "لا شيء"), 12)
    _para(doc, "ملاحظات:", 13, bold=True)
    _para(doc, "١- كل رقم وتاريخ واسم في هذه المسودة منقول من الملف، ولم يُضف شيء من خارجها.", 12)
    _para(doc, "٢- الوقائع منقولة بنص الملف؛ تحتاج صياغة دفاع قبل التقديم.", 12)
    _para(doc, "٣- الدفوع والطلبات مواضعها نقاط فاضية بقصد.", 12)
    doc.save(out_path)
    return out_path, f
