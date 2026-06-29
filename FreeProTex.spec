# PyInstaller spec for FREE PRO TEX (onedir, multiprocessing-friendly).
# Build:  .venv\Scripts\python.exe -m PyInstaller FreeProTex.spec --noconfirm
from PyInstaller.utils.hooks import collect_all

# OpenImageIO ships its DLLs in OpenImageIO/bin and loads them at runtime via
# os.add_dll_directory; collect_all preserves that folder structure in the bundle.
oiio_datas, oiio_bins, oiio_hidden = collect_all("OpenImageIO")

block_cipher = None

a = Analysis(
    ["run_gui.py"],
    pathex=["src"],
    binaries=oiio_bins,
    datas=oiio_datas,
    hiddenimports=[
        "OpenImageIO",
        "texproxy", "texproxy.gui", "texproxy.processor",
        "texproxy.imageops", "texproxy.scanner", "texproxy.settings",
        "texproxy.cli",
    ] + oiio_hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
        "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtMultimedia",
        "PySide6.QtQuick", "PySide6.QtQml", "matplotlib", "PIL",
    ],
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="FreeProTex",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,           # GUI app, no console window
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe, a.binaries, a.datas,
    strip=False, upx=False, upx_exclude=[],
    name="FreeProTex",
)
