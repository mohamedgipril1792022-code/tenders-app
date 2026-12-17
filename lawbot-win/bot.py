# -*- coding: utf-8 -*-
"""Telegram bot: any judgment or case file in, an editable Arabic Word file out.

Two ways to run it:

    python bot.py --loop      long polling daemon (a VPS or any always-on host)
    python bot.py --once      one poll cycle then exit (a 5-minute cron job)

The bot only talks to the person who is allowed to use it (OWNER_ID when set).
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
import traceback

import memo as memo_mod
import converter
from telegram_api import Telegram, TelegramError

HELP = (
    "ابعتلي أي PDF أو صورة (حكم، أوراق دعوى، مذكرة) وأرجّعلك:\n"
    "• ملف Word عربي RTL قابل للتعديل — نفس الفقرات والجداول وترتيب الصفحات\n"
    "• نسخة PDF من الناتج\n\n"
    "لو عايز مسودة مذكرة كمان، اكتب في وصف الملف: مذكرة\n"
    "أو ابعت /مذكرة بعد التحويل.\n\n"
    "أوامر: /حالة (استهلاك OCR) — /مساعدة"
)

WORKDIR = os.environ.get("LAWBOT_DATA", os.path.join(tempfile.gettempdir(), "lawbot"))
MAX_MB = 20


def log(*parts):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *parts, flush=True)


def _chat_dir(chat_id):
    path = os.path.join(WORKDIR, str(chat_id))
    os.makedirs(path, exist_ok=True)
    return path


def _remember(chat_id, result):
    """Keep the last converted text so /مذكرة can reuse it."""
    path = os.path.join(_chat_dir(chat_id), "last.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"text": result.get("text", ""),
                   "source": os.path.basename(result.get("source", "")),
                   "stats": result.get("stats", {})}, fh, ensure_ascii=False)


def _last(chat_id):
    path = os.path.join(_chat_dir(chat_id), "last.json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None


def _mode_text(stats):
    mode = stats.get("mode", "")
    if mode == "ocr":
        return "صفحات ممسوحة — قُرئت بالـOCR"
    if mode in ("bbox", "xml", "layout"):
        return "ملف نصي — النص اتقرأ كما هو"
    return mode or "غير معروف"


def _report_text(result):
    st = result.get("stats", {})
    lines = ["تم التحويل ✅",
             "%s صفحة — %s" % (st.get("pages", "?"), _mode_text(st))]
    extra = []
    if st.get("tables"):
        extra.append("%s جدول" % st["tables"])
    if st.get("paragraphs"):
        extra.append("%s فقرة" % st["paragraphs"])
    if extra:
        lines.append(" | ".join(extra))
    if st.get("mode") == "ocr":
        lines.append("ملاحظة: القراءة البصرية قد تخطئ في الأرقام — راجعها في الملف.")
    return "\n".join(lines)


def convert_job(tg, chat_id, paths, caption, reply_to):
    tg.send_chat_action(chat_id, "typing")
    tg.send_message(chat_id, "استلمت %d ملف، ببدأ التحويل…" % len(paths), reply_to=reply_to)
    for path in paths:
        try:
            result = converter.convert_file(path, out_dir=_chat_dir(chat_id))
        except Exception as exc:
            log("convert failed", path, exc)
            tg.send_message(chat_id, "مش عارف أحوّل الملف ده: %s" % str(exc)[:200],
                            reply_to=reply_to)
            continue
        _remember(chat_id, result)
        tg.send_message(chat_id, _report_text(result), reply_to=reply_to)
        base = os.path.splitext(os.path.basename(result["source"]))[0]
        if result.get("docx"):
            tg.send_document(chat_id, result["docx"], caption="%s — Word" % base,
                             reply_to=reply_to)
        if result.get("pdf"):
            tg.send_document(chat_id, result["pdf"], caption="%s — PDF" % base,
                             reply_to=reply_to)
        if "مذكرة" in (caption or ""):
            send_memo(tg, chat_id, result.get("text", ""),
                      os.path.basename(result.get("source", "")), reply_to)


def send_memo(tg, chat_id, text, source_name, reply_to=None):
    if not text.strip():
        tg.send_message(chat_id, "مفيش نص كفاية لعمل مذكرة. ابعت الملف تاني.",
                        reply_to=reply_to)
        return
    out = os.path.join(_chat_dir(chat_id), "مسودة مذكرة.docx")
    memo_mod.build_memo(text, out, source_name=source_name)
    pdf = __import__("pdfdocx.docx_writer", fromlist=["x"]).docx_to_pdf(out, _chat_dir(chat_id))
    tg.send_message(chat_id,
                    "المسودة جاهزة — الوقائع منقولة من الملف، والدفوع والطلبات نقاط فاضية، "
                    "وفي آخرها ورقة مراجعة داخلية مش للرفع للمحكمة.",
                    reply_to=reply_to)
    tg.send_document(chat_id, out, caption="مسودة مذكرة — Word", reply_to=reply_to)
    if pdf:
        tg.send_document(chat_id, pdf, caption="مسودة مذكرة — PDF", reply_to=reply_to)


def handle_message(tg, msg, owner_only=True):
    chat = msg.get("chat", {})
    chat_id = chat.get("id")
    if chat_id is None:
        return
    owner = (os.environ.get("OWNER_ID", "") or "8278518148").strip()
    if owner and str(chat_id) != owner:
        log("ignored message from", chat_id)
        return
    text = (msg.get("text") or "").strip()
    caption = msg.get("caption") or ""
    msg_id = msg.get("message_id")

    if text.startswith("/start") or text.startswith("/مساعدة") or text.startswith("/help"):
        tg.send_message(chat_id, HELP, reply_to=msg_id)
        return
    if text.startswith("/حالة") or text.startswith("/status"):
        from pdfdocx import ocr
        left = ocr.vision_left() if ocr.vision_key() else 0
        engine = "Google Vision" if ocr.vision_key() else "Tesseract فقط (مفيش مفتاح Vision)"
        tg.send_message(chat_id, "المحرك: %s\nالمتبقي من حد Vision هذا الشهر: %d"
                        % (engine, left), reply_to=msg_id)
        return
    if text.startswith("/مذكرة"):
        last = _last(chat_id)
        if not last:
            tg.send_message(chat_id, "مفيش ملف محوّل قريب. ابعت الملف واكتب في وصفه: مذكرة",
                            reply_to=msg_id)
            return
        send_memo(tg, chat_id, last.get("text", ""), last.get("source", ""), msg_id)
        return

    if msg.get("document"):
        doc = msg["document"]
        size_mb = (doc.get("file_size") or 0) / (1024 * 1024)
        if size_mb > MAX_MB:
            tg.send_message(chat_id, "الملف أكبر من %d ميجا، وتليجرام مش بيسمحلي أنزّله. "
                                     "قسّمه أو صغّره." % MAX_MB, reply_to=msg_id)
            return
        name = doc.get("file_name") or "ملف"
        dest = os.path.join(_chat_dir(chat_id), name)
        try:
            tg.download_file(doc["file_id"], dest)
        except TelegramError as exc:
            tg.send_message(chat_id, "نزل الملف فشل: %s" % str(exc)[:200], reply_to=msg_id)
            return
        convert_job(tg, chat_id, [dest], caption, msg_id)
        return

    if msg.get("photo"):
        # best resolution is the last entry
        photo = msg["photo"][-1]
        dest = os.path.join(_chat_dir(chat_id), "صورة-%s.jpg" % photo.get("file_unique_id", int(time.time())))
        try:
            tg.download_file(photo["file_id"], dest)
        except TelegramError as exc:
            tg.send_message(chat_id, "نزل الصورة فشل: %s" % str(exc)[:200], reply_to=msg_id)
            return
        convert_job(tg, chat_id, [dest], caption, msg_id)
        return

    tg.send_message(chat_id, "ابعت الملف كـ PDF أو صورة، وأنا أطلعلك Word.", reply_to=msg_id)


def handle_batch(tg, updates):
    """Group album photos together, then handle every message in order."""
    albums = {}
    for upd in updates:
        msg = upd.get("message") or {}
        group = msg.get("media_group_id")
        if group and msg.get("photo"):
            albums.setdefault(group, []).append(msg)

    done = set()
    for upd in updates:
        msg = upd.get("message") or {}
        if not msg:
            continue
        group = msg.get("media_group_id")
        if not (group and msg.get("photo")):
            handle_message(tg, msg)
            continue
        if group in done:
            continue
        done.add(group)
        msgs = sorted(albums[group], key=lambda m: m.get("message_id", 0))
        chat_id = msgs[0]["chat"]["id"]
        paths = []
        for m in msgs:
            photo = m["photo"][-1]
            dest = os.path.join(_chat_dir(chat_id),
                                "صفحة-%s.jpg" % photo.get("file_unique_id", m.get("message_id")))
            try:
                tg.download_file(photo["file_id"], dest)
                paths.append(dest)
            except TelegramError as exc:
                log("album photo failed", exc)
        if paths:
            convert_job(tg, chat_id, paths, msgs[0].get("caption") or "",
                        msgs[0].get("message_id"))


def run_once(tg, rounds=5):
    """Process everything pending, then confirm the offset with Telegram."""
    processed = 0
    last_id = None
    for _ in range(rounds):
        updates = tg.get_updates(offset=last_id, timeout=0)
        if not updates:
            break
        last_id = updates[-1]["update_id"] + 1
        handle_batch(tg, updates)
        processed += len(updates)
        if len(updates) < 100:
            break
    if last_id is not None:
        tg.get_updates(offset=last_id, timeout=0)   # confirms what we handled
    log("cycle done, updates:", processed)
    return processed


def run_loop(tg):
    offset = None
    me = tg.get_me()
    log("bot running as @%s" % me.get("username"))
    while True:
        try:
            updates = tg.get_updates(offset=offset, timeout=50)
        except TelegramError as exc:
            log("poll error", exc)
            time.sleep(5)
            continue
        if not updates:
            continue
        offset = updates[-1]["update_id"] + 1
        try:
            handle_batch(tg, updates)
        except Exception:
            log("handler crash:\n" + traceback.format_exc())


def selftest(path):
    """Run the pipeline on a local file without Telegram."""
    out = converter.convert_file(path)
    print(json.dumps({"docx": out["docx"], "pdf": out["pdf"], "stats": out["stats"]},
                     ensure_ascii=False, indent=2))
    print("---- summary ----")
    for line in memo_mod.summary_lines(out["text"]):
        print(line)
    print("---- fields ----")
    print(json.dumps(memo_mod.extract_fields(out["text"]), ensure_ascii=False, indent=2))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--loop", action="store_true", help="long polling daemon")
    ap.add_argument("--once", action="store_true", help="one poll cycle then exit")
    ap.add_argument("--selftest", metavar="FILE", help="convert a local file, no Telegram")
    args = ap.parse_args(argv)
    os.makedirs(WORKDIR, exist_ok=True)

    if args.selftest:
        return selftest(args.selftest)

    tg = Telegram()
    if args.loop:
        run_loop(tg)
    else:
        run_once(tg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
