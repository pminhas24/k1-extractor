# PyInstaller spec for the K-1 Extractor standalone Windows app.
#
# Build (PyInstaller must already be installed -- it is a BUILD-ONLY tool, never
# added to requirements.txt and never imported by the app itself; see STATE.md /
# TECHNICAL.md for why this is a deliberate, approved exception to the frozen-
# dependency rule):
#
#     python -m PyInstaller k1_extractor.spec --clean
#
# Output: dist/K1Extractor.exe (single file, no console dependencies needed
# beyond what's bundled here). Console stays visible on purpose -- the user
# closes it to stop the local server.

import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

block_cipher = None

# pdfplumber/pdfminer.six ship font-metrics/encoding data as package data that
# PyInstaller's default import analysis won't pick up automatically -- without
# this, extraction silently breaks or raises FileNotFoundError only inside the
# frozen exe (not in the dev environment), which is exactly the failure mode
# to watch for when testing the build.
datas = []
datas += collect_data_files("pdfminer")
datas += collect_data_files("pdfplumber")
# The page pictures: pypdfium2 reads its version files at import, and the PDFium
# library itself sits in pypdfium2_raw.
datas += collect_data_files("pypdfium2")
datas += collect_data_files("pypdfium2_raw")
datas += [("templates", "templates"), ("static", "static")]

hiddenimports = []
hiddenimports += collect_submodules("pdfminer")
hiddenimports += collect_submodules("pdfplumber")
hiddenimports += collect_submodules("pypdfium2")
hiddenimports += ["pypdfium2_raw", "PIL.Image", "PIL.PngImagePlugin", "PIL.JpegImagePlugin"]
hiddenimports += ["openpyxl", "openpyxl.cell._writer"]

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=collect_dynamic_libs("pypdfium2_raw"),
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    cipher=block_cipher,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="K1Extractor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,  # keep visible: closing this window stops the local server
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
