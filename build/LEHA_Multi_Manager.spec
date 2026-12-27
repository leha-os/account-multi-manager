# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path
from PyInstaller.utils.hooks import collect_all

PROJECT_ROOT = Path(SPECPATH).resolve().parent
ASSETS_DIR = PROJECT_ROOT / "assets"
VERSION_FILE = PROJECT_ROOT / "build" / "version_info.txt"

ctk_datas, ctk_binaries, ctk_hiddenimports = collect_all("customtkinter")

datas = [
    (str(ASSETS_DIR / "logo.png"), "assets"),
    (str(ASSETS_DIR / "app_icon.ico"), "assets"),
] + ctk_datas

binaries = list(ctk_binaries)

hiddenimports = list(
    dict.fromkeys(
        ctk_hiddenimports
        + [
            "leha_multi_manager",
            "leha_multi_manager.config",
            "leha_multi_manager.manager",
            "leha_multi_manager.paths",
            "leha_multi_manager.proxy",
            "leha_multi_manager.ui",
            "leha_multi_manager.win_utils",
            "pywintypes",
            "win32api",
            "win32gui",
            "win32con",
            "win32process",
            "PIL._tkinter_finder",
        ]
    )
)

a = Analysis(
    [str(PROJECT_ROOT / "main.py")],
    pathex=[str(PROJECT_ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="LEHA_Multi_Manager",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ASSETS_DIR / "app_icon.ico"),
    version=str(VERSION_FILE),
)
