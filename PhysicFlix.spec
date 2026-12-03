# -*- mode: python ; coding: utf-8 -*-
# Receita do PyInstaller: gera dist\PhysicFlix\PhysicFlix.exe (pasta única: abre rápido e
# é menos barrado por antivírus do que o modo "arquivo único").
# Use pelo build.bat ou:  pyinstaller PhysicFlix.spec --noconfirm
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH)
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()

nums = ([n for n in VERSION.split("-")[0].split(".") if n.isdigit()] + ["0", "0", "0", "0"])[:4]
(ROOT / "build").mkdir(exist_ok=True)
(ROOT / "build" / "version_info.txt").write_text(f"""
VSVersionInfo(
  ffi=FixedFileInfo(filevers=({",".join(nums)}), prodvers=({",".join(nums)}), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('041604B0', [
      StringStruct('CompanyName', 'PhysicFlix'),
      StringStruct('FileDescription', 'PhysicFlix - acervo de mídias físicas'),
      StringStruct('FileVersion', '{VERSION}'),
      StringStruct('InternalName', 'PhysicFlix'),
      StringStruct('OriginalFilename', 'PhysicFlix.exe'),
      StringStruct('ProductName', 'PhysicFlix'),
      StringStruct('ProductVersion', '{VERSION}')])]),
    VarFileInfo([VarStruct('Translation', [0x0416, 1200])])]
)
""", encoding="utf-8")

datas = [(str(ROOT / "web"), "web"), (str(ROOT / "assets"), "assets"), (str(ROOT / "VERSION"), ".")]
if (ROOT / "tools" / "pinned.json").exists():           # hashes fixados das ferramentas (gerados no build)
    datas.append((str(ROOT / "tools" / "pinned.json"), "tools"))
datas += collect_data_files("webview")                  # WebView2Loader.dll e scripts do pywebview
hidden = collect_submodules("webview.platforms") + collect_submodules("physicflix") + ["clr", "clr_loader"]

a = Analysis(
    [str(ROOT / "app.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hidden,
    excludes=["tkinter", "unittest", "pydoc", "test", "PyQt5", "PyQt6", "PySide2", "PySide6", "gi"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="PhysicFlix",
    icon=str(ROOT / "assets" / "physicflix.ico"),
    version=str(ROOT / "build" / "version_info.txt"),
    console=False,          # sem janela preta
    upx=False,              # UPX costuma gerar falso positivo em antivírus
)
coll = COLLECT(exe, a.binaries, a.datas, name="PhysicFlix", upx=False)
