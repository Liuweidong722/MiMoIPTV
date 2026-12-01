# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec：onedir 便于安装器打包。"""

from pathlib import Path

block_cipher = None
ROOT = Path(SPECPATH)
ASSETS = ROOT / "assets"

datas = []
if ASSETS.exists():
    for p in ASSETS.glob("*.m3u"):
        datas.append((str(p), "assets"))

a = Analysis(
    [str(ROOT / "build_entry.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=[
        "mimo_iptv",
        "mimo_iptv.app",
        "mimo_iptv.player",
        "mimo_iptv.playlist",
        "mimo_iptv.m3u",
        "mimo_iptv.config",
        "mimo_iptv.favorites",
        "mimo_iptv.models",
        "customtkinter",
        "vlc",
        "requests",
        "PIL",
        "PIL._tkinter_finder",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MiMoIPTV",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="MiMoIPTV",
)
