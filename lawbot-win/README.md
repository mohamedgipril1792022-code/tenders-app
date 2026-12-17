# LawToWord — PDF/صور ← Word عربي قابل للتعديل

محرك واحد + واجهة ويندوز. المحرك منفصل عن الواجهة عشان يتركب على أندرويد بعدين.

## الملفات
- `app.py` — واجهة ويندوز (PySide6، نافذة واحدة).
- `converter.py` — المدخل الموحّد: ملف → docx (+pdf).
- `pdfdocx/` — المحرك:
  - `poppler.py` — قراءة PDF النصي مع الإحداثيات، وقلب الترتيب المرئي لترتيب قراءة عربي.
  - `textfix.py` — تطبيع النص، إصلاح لام/ألف المقلوبة، قاموس عربي للتحقق.
  - `layout.py` — تجميع السطور في فقرات وكشف الجداول.
  - `docx_writer.py` — كتابة Word بـRTL وخط عربي.
  - `ocr.py` — Vision (أساسي) + Tesseract (احتياطي) + سقف شهري.
  - `pipeline.py` — التجميع النهائي.
- `preprocess.py` — تصحيح الميل، التباين، رفع الدقة قبل OCR.
- `memo.py` — ملخص ومسودة مذكرة (لاحقًا).

## التشغيل من المصدر
```
pip install -r requirements.txt
sudo apt install poppler-utils tesseract-ocr tesseract-ocr-ara   # أو نوافذ: ضم مجلد poppler
set GOOGLE_VISION_KEY=...       # اختياري؛ لو فاضي يمشي Tesseract
python app.py
```

## بناء exe
```
pip install pyinstaller
# حط ملفات poppler في vendor/poppler (pdftotext.exe, pdftoppm.exe, pdfinfo.exe, pdftohtml.exe)
pyinstaller build.spec
```

## المعالجة المسبقة (preprocess.py) — مقفولة افتراضيًا
`OCR_PREPROCESS=0` هو الافتراضي. جرّبناها على حكم ٢٥٣٠٤ (سكانر CamScanner نضيف) فطلعت **أقل** دقة من غيرها:
ضاع سطر «حكمت المحكمة» واسم المدعي، والأرقام بقت أسوأ، بعد ما اتضاف تباين وفلتر متوسط. الفلتر المتوسط اتشال من الكود
لأنه بيضيّع خطوط العربي الرفيعة. تتفتح تاني (`OCR_PREPROCESS=1`) لما نجربها مع Vision على عينات متعددة.

## ملاحظات جودة
- العربية في PDF النصي تخرج غالبًا بترتيب مرئي مقلوب: المحرك بيقلبها ويعيد ترتيب الكلمات بكلمة-بكلمة عبر القاموس.
- الأرقام في OCR أضعف نقطة؛ أي رقم غير موثوق بيتحوّل «………» بدل التخمين.
