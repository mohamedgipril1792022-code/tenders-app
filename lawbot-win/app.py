# -*- coding: utf-8 -*-
"""LawToWord - one window: drop a PDF or photos, get an editable Arabic .docx.

Run it:      python app.py
Screenshot:  python app.py --screenshot out.png     (for testing)
"""
import json
import os
import sys
import traceback

from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QMainWindow, QMessageBox,
                               QProgressBar, QPushButton, QSpinBox, QVBoxLayout, QWidget)
from PySide6.QtCore import QUrl

import converter

APP_NAME = "LawToWord"
CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".lawtoword.json")
PDF_EXT = {".pdf"}
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp"}


def load_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def save_config(cfg):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, ensure_ascii=False, indent=2)
    except Exception:
        pass


class DropArea(QFrame):
    dropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setMinimumHeight(110)
        self.setStyleSheet(
            "QFrame {border: 2px dashed #8a8a8a; border-radius: 10px; background: #fafafa;}")
        lay = QVBoxLayout(self)
        self.label = QLabel("اسحب هنا ملف PDF أو صور\nأو اضغط «اختار ملفات»")
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setStyleSheet("border: none; color: #555; font-size: 15px;")
        lay.addWidget(self.label)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        paths = [p for p in paths if os.path.splitext(p)[1].lower() in (PDF_EXT | IMG_EXT)]
        if paths:
            self.dropped.emit(paths)


class Worker(QThread):
    progress = Signal(int)
    status = Signal(str)
    finished_file = Signal(str, str)     # docx path, error text
    done = Signal()

    def __init__(self, files, font_name, font_size):
        super().__init__()
        self.files = files
        self.font_name = font_name
        self.font_size = font_size
        self.outputs = []

    def run(self):
        total = len(self.files)
        for i, path in enumerate(self.files):
            self.status.emit("بشتغل على: %s" % os.path.basename(path))
            self.progress.emit(int(i * 100 / max(total, 1)))
            try:
                result = converter.convert_file(path, out_dir=os.path.dirname(path) or ".",
                                                body_size=float(self.font_size))
                self.outputs.append(result["docx"])
                self.finished_file.emit(result["docx"], "")
            except Exception as exc:
                traceback.print_exc()
                self.finished_file.emit("", "%s: %s" % (os.path.basename(path), exc))
        self.progress.emit(100)
        self.status.emit("خلصت")
        self.done.emit()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("LawToWord — PDF وصور ← وورد عربي")
        self.resize(760, 560)
        self.cfg = load_config()
        self.files = []
        self.last_docx = None
        self.worker = None

        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)

        title = QLabel("تحويل حكم أو أوراق إلى Word عربي قابل للتعديل")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet("font-size: 17px; font-weight: bold;")
        root.addWidget(title)

        self.drop = DropArea()
        self.drop.dropped.connect(self.add_files)
        root.addWidget(self.drop)

        row = QHBoxLayout()
        self.btn_pick = QPushButton("اختار ملفات")
        self.btn_pick.clicked.connect(self.pick_files)
        self.btn_clear = QPushButton("فضّي القائمة")
        self.btn_clear.clicked.connect(self.clear_files)
        row.addWidget(self.btn_pick)
        row.addWidget(self.btn_clear)
        row.addStretch(1)
        root.addLayout(row)

        self.listw = QListWidget()
        root.addWidget(self.listw, 1)

        settings = QHBoxLayout()
        settings.addWidget(QLabel("الخط:"))
        self.font_box = QComboBox()
        self.font_box.addItems(["Traditional Arabic", "Simplified Arabic", "Amiri", "Noto Naskh Arabic"])
        self.font_box.setCurrentText(self.cfg.get("font", "Traditional Arabic"))
        settings.addWidget(self.font_box)
        settings.addWidget(QLabel("المقاس:"))
        self.size_box = QSpinBox()
        self.size_box.setRange(10, 20)
        self.size_box.setValue(int(self.cfg.get("size", 14)))
        settings.addWidget(self.size_box)
        settings.addStretch(1)
        root.addLayout(settings)

        key_row = QHBoxLayout()
        key_row.addWidget(QLabel("مفتاح Google Vision:"))
        self.key_edit = QLineEdit(self.cfg.get("vision_key", ""))
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("اختياري — لو فاضي يستخدم Tesseract")
        key_row.addWidget(self.key_edit, 1)
        root.addLayout(key_row)

        from pdfdocx import ocr as _ocr, ocr_win as _ocr_win
        try:
            ok, msg = _ocr_win.engine_info()
        except Exception as exc:
            ok, msg = False, "قارئ ويندوز غير متاح: %s" % exc
        if ok and not self.key_edit.text().strip():
            engine_line = "المحرك: %s" % msg
        elif ok:
            engine_line = "المحرك: %s — ومفتاح Vision موجود كاحتياط" % msg
        elif self.key_edit.text().strip():
            engine_line = "المحرك: Vision (مفتاح موجود) — %s" % msg
        else:
            engine_line = "المحرك: Tesseract — %s" % msg
        self.engine_label = QLabel(engine_line)
        self.engine_label.setStyleSheet("color: #0b6b2f; font-size: 11px;" if ok else "color: #a33; font-size: 11px;")
        self.engine_label.setWordWrap(True)
        root.addWidget(self.engine_label)

        hint = QLabel("بمفتاح Vision الأرقام والعربي أدق بكتير — من غيره البرنامج بيقرا بـTesseract.")
        hint.setStyleSheet("color: #777; font-size: 11px;")
        root.addWidget(hint)

        self.bar = QProgressBar()
        self.bar.setValue(0)
        root.addWidget(self.bar)

        self.status = QLabel("جاهز")
        self.status.setStyleSheet("color: #555;")
        root.addWidget(self.status)

        actions = QHBoxLayout()
        self.btn_go = QPushButton("حوّل")
        self.btn_go.setMinimumHeight(38)
        self.btn_go.clicked.connect(self.start)
        self.btn_open = QPushButton("افتح الوورد")
        self.btn_open.setMinimumHeight(38)
        self.btn_open.setEnabled(False)
        self.btn_open.clicked.connect(self.open_docx)
        actions.addWidget(self.btn_go, 2)
        actions.addWidget(self.btn_open, 1)
        root.addLayout(actions)

        self.apply_font()

    # ---------------------------------------------------------------- files
    def add_files(self, paths):
        for p in paths:
            if p not in self.files:
                self.files.append(p)
                self.listw.addItem(os.path.basename(p))
        self.status.setText("%d ملف في القائمة" % len(self.files))

    def pick_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "اختار ملفات", "", "PDF وصور (*.pdf *.jpg *.jpeg *.png *.webp *.tif *.tiff *.bmp)")
        if paths:
            self.add_files(paths)

    def clear_files(self):
        self.files = []
        self.listw.clear()
        self.bar.setValue(0)
        self.status.setText("جاهز")
        self.last_docx = None
        self.btn_open.setEnabled(False)

    # ------------------------------------------------------------ conversion
    def apply_font(self):
        fam = self.font_box.currentText()
        size = self.size_box.value()
        self.centralWidget().setFont(QFont(fam, size - 2))

    def start(self):
        if not self.files:
            QMessageBox.information(self, APP_NAME, "ضيف ملف أو صورة الأول.")
            return
        key = self.key_edit.text().strip()
        if key:
            os.environ["GOOGLE_VISION_KEY"] = key
        else:
            os.environ.pop("GOOGLE_VISION_KEY", None)
        self.cfg.update({"font": self.font_box.currentText(),
                         "size": self.size_box.value(),
                         "vision_key": key})
        save_config(self.cfg)
        from pdfdocx import docx_writer
        docx_writer.AR_FONT = self.font_box.currentText()
        self.btn_go.setEnabled(False)
        self.bar.setValue(0)
        self.worker = Worker(list(self.files), self.font_box.currentText(), self.size_box.value())
        self.worker.progress.connect(self.bar.setValue)
        self.worker.status.connect(self.status.setText)
        self.worker.finished_file.connect(self.file_done)
        self.worker.done.connect(self.all_done)
        self.worker.start()

    def file_done(self, docx_path, error):
        if error:
            self.status.setText("فشل: " + error)
            return
        self.last_docx = docx_path
        self.btn_open.setEnabled(True)
        self.status.setText("تم: " + os.path.basename(docx_path))

    def all_done(self):
        self.btn_go.setEnabled(True)
        if self.last_docx:
            self.status.setText("خلصت — اضغط «افتح الوورد»")

    def open_docx(self):
        if not self.last_docx:
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.last_docx))


def main():
    app = QApplication(sys.argv)
    win = MainWindow()
    win.show()
    if "--screenshot" in sys.argv:
        target = sys.argv[sys.argv.index("--screenshot") + 1]

        def grab():
            win.grab().save(target)
            app.quit()
        from PySide6.QtCore import QTimer
        QTimer.singleShot(700, grab)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
