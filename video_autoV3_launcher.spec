# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

from PyInstaller.utils.hooks import collect_all


playwright_datas, playwright_binaries, playwright_hiddenimports = collect_all("playwright")
ms_playwright_root = Path.home() / "AppData" / "Local" / "ms-playwright"
extra_playwright_datas = []

if ms_playwright_root.exists():
    required_dirs = [
        "chromium-1208",
        "chromium_headless_shell-1208",
        "ffmpeg-1011",
    ]
    for dirname in required_dirs:
        source_dir = ms_playwright_root / dirname
        if source_dir.exists():
            extra_playwright_datas.append(
                (
                    str(source_dir),
                    f"playwright/driver/package/.local-browsers/{dirname}",
                )
            )

a = Analysis(
    ["D:\\Seed2.0-1\\seedance_launcher_gui.py"],
    pathex=["D:\\Seed2.0-1"],
    binaries=playwright_binaries,
    datas=playwright_datas + extra_playwright_datas,
    hiddenimports=playwright_hiddenimports + [
        "dreamina_register_playwright_usa",
        "license_client",
        "machine_code",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="video autoV5.0_启动器",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    icon=["D:\\Seed2.0-1\\movie.ico"],
)
