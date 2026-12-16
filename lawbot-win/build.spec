# PyInstaller spec: pyinstaller build.spec  ->  dist/LawToWord.exe
# poppler binaries are bundled from vendor/poppler (pdftotext, pdftoppm, pdfinfo, pdftohtml).
import os
from PyInstaller.utils.hooks import collect_data_files

block_cipher = None
binaries = []
poppler_dir = os.path.join("vendor", "poppler")
if os.path.isdir(poppler_dir):
    for name in ("pdftotext.exe", "pdftoppm.exe", "pdfinfo.exe", "pdftohtml.exe"):
        p = os.path.join(poppler_dir, name)
        if os.path.exists(p):
            binaries.append((p, "."))

a = Analysis(
    ["app.py"],
    pathex=["."],
    binaries=binaries,
    datas=[("pdfdocx/ar.dic", "pdfdocx")],
    hiddenimports=["pdfdocx", "converter", "preprocess", "memo"],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    cipher=block_cipher,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(pyz, a.scripts, a.binaries, a.zipfiles, a.datas, [],
          name="LawToWord", debug=False, strip=False, upx=True,
          console=False, icon=None)
