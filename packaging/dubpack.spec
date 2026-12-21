# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Choicer Voicer Dub-Pack Studio (macOS .app and Windows onedir)."""

from pathlib import Path
import sys

SPEC_DIR = Path(SPECPATH).resolve()
REPO_ROOT = SPEC_DIR.parent
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"
ML_WORKER = REPO_ROOT / "backend" / "src" / "dubpack" / "pipeline" / "ml_worker.py"
BIN_DIR = SPEC_DIR / "bin"

datas = [
    (str(ML_WORKER), "."),
]
if FRONTEND_DIST.is_dir():
    datas.append((str(FRONTEND_DIST), "frontend_dist"))

binaries = []
if BIN_DIR.is_dir():
    for item in BIN_DIR.iterdir():
        if item.is_file():
            binaries.append((str(item), "bin"))

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "yt_dlp",
]

a = Analysis(
    [str(SPEC_DIR / "launcher.py")],
    pathex=[str(REPO_ROOT / "backend" / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["torch", "whisperx", "audio_separator"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ChoicerVoicerDubPackStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="ChoicerVoicerDubPackStudio",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Choicer Voicer Dub-Pack Studio.app",
        icon=None,
        bundle_identifier="com.danieltan245.choicervoicerdubpackstudio",
        info_plist={
            "CFBundleShortVersionString": "0.1.0",
            "CFBundleName": "Choicer Voicer Dub-Pack Studio",
            "NSHighResolutionCapable": True,
        },
    )
