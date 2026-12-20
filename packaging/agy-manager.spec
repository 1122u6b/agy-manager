# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the agy-manager desktop app.

Builds a windowed executable from gui.py (which imports manager.py):

  - Windows : a single-file  agy-manager.exe   (dist/agy-manager.exe)
  - macOS   : an app bundle   agy-manager.app   (dist/agy-manager.app)
  - Linux   : a one-dir build  dist/agy-manager/

Usage (from the repo root):

  pip install -r requirements-gui.txt pyinstaller
  pyinstaller packaging/agy-manager.spec --noconfirm

An optional icon is picked up automatically if present:
  packaging/agy-manager.ico   (Windows)
  packaging/agy-manager.icns  (macOS)
"""
import sys
from pathlib import Path

APP_NAME = "agy-manager"            # internal binary/bundle folder name
APP_DISPLAY = "反重力管理器"          # user-facing name (Finder, menu bar, Dock)
BUNDLE_ID = "dev.qnix.agymanager"

# SPECPATH is injected by PyInstaller: the directory holding this spec file.
SPEC_DIR = Path(SPECPATH).resolve()
ROOT = SPEC_DIR.parent

_ico = SPEC_DIR / f"{APP_NAME}.ico"
_icns = SPEC_DIR / f"{APP_NAME}.icns"
win_icon = str(_ico) if _ico.exists() else None
mac_icon = str(_icns) if _icns.exists() else None

font_datas = [(str(p), "assets/fonts")
              for p in (ROOT / "assets" / "fonts").glob("*.ttf")]

a = Analysis(
    [str(ROOT / "gui.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=font_datas,
    hiddenimports=["manager"],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        # Trim unused heavy Qt modules to keep the build smaller.
        "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuick3D",
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
        "PySide6.Qt3DCore", "PySide6.QtCharts", "PySide6.QtDataVisualization",
        "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
        "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtSql",
        "tkinter", "test", "unittest",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

if sys.platform == "win32":
    # Single self-contained .exe
    exe = EXE(
        pyz, a.scripts, a.binaries, a.datas, [],
        name=APP_NAME,
        console=False,
        disable_windowed_traceback=False,
        upx=False,
        icon=win_icon,
    )
else:
    # One-dir build; on macOS it is wrapped into an .app bundle below.
    exe = EXE(
        pyz, a.scripts, [],
        exclude_binaries=True,
        name=APP_NAME,
        console=False,
        upx=False,
        icon=mac_icon,
    )
    coll = COLLECT(
        exe, a.binaries, a.datas,
        upx=False,
        name=APP_NAME,
    )
    if sys.platform == "darwin":
        app = BUNDLE(
            coll,
            name=f"{APP_NAME}.app",
            icon=mac_icon,
            bundle_identifier=BUNDLE_ID,
            info_plist={
                "CFBundleName": APP_DISPLAY,
                "CFBundleDisplayName": APP_DISPLAY,
                "NSHighResolutionCapable": True,
                # The patcher shells out to codesign; no special entitlements needed here.
                "LSMinimumSystemVersion": "11.0",
            },
        )
