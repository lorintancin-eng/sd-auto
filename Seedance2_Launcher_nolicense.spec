# -*- mode: python ; coding: utf-8 -*-

from pathlib import Path

from PyInstaller.utils.hooks import collect_all


project_dir = Path(SPECPATH).resolve()
extension_dir = project_dir / "国际即梦无水印下载插件_开发者版"
bundled_browsers_dir = project_dir / "browsers"
nolicense_runtime_hook = project_dir / "pyi_rth_nolicense.py"

playwright_datas, playwright_binaries, playwright_hiddenimports = collect_all("playwright")

datas = list(playwright_datas)
if extension_dir.exists():
    datas.append((str(extension_dir), "国际即梦无水印下载插件_开发者版"))
if bundled_browsers_dir.exists():
    datas.append((str(bundled_browsers_dir), "browsers"))

a = Analysis(
    [str(project_dir / "seedance_launcher_gui.py")],
    pathex=[str(project_dir)],
    binaries=playwright_binaries,
    datas=datas,
    hiddenimports=playwright_hiddenimports + [
        "dreamina_register_playwright_usa",
        "license_client",
        "machine_code",
        "runtime_flags",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(nolicense_runtime_hook)],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="Seedance2.0_Launcher_nolicense",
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
    icon=[str(project_dir / "movie.ico")],
)
