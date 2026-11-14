# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec — builds the portable Windows release of NextFrame.

Build it through ``build-release.ps1`` rather than calling PyInstaller by hand:
that script builds ``shared/`` and ``frontend/`` first, warms the tiktoken cache,
and assembles the final release folder.

The result is a *onedir* bundle (a folder with ``NextFrame.exe`` plus an
``_internal`` directory) rather than a onefile build, because onefile has to
unpack ~40 MB into a temp directory on every launch — a several-second delay
each time you want to write a sentence.
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

# SPECPATH is the directory holding this spec file, i.e. packaging/.
ROOT = Path(SPECPATH).resolve().parent
SERVER = ROOT / "server"

NAME = "NextFrame"

# ── Read-only assets, copied verbatim into the bundle ──
datas = [
    # Prebuilt UI: this is what removes the Node/Vite requirement on the
    # target machine. main.py serves it from the same origin as the API.
    (str(ROOT / "frontend" / "dist"), "frontend/dist"),
    # Seeded as the portable folder's .env on first run.
    (str(ROOT / ".env.example"), "."),
    # Copied into projects/ on first launch so there is something to open.
    (str(ROOT / "packaging" / "sample_project"), "sample_project"),
]

# tiktoken vocabulary. scan_service resolves cl100k_base at import time, so a
# machine without this file (and without network) cannot even start the app.
_tiktoken_cache = ROOT / "packaging" / "tiktoken_cache"
if _tiktoken_cache.is_dir():
    datas.append((str(_tiktoken_cache), "tiktoken_cache"))

# ── Modules imported dynamically, so static analysis misses them ──
hiddenimports = [
    # tiktoken discovers its encoding definitions via pkgutil over this
    # namespace package; without it get_encoding() finds no plugins.
    "tiktoken_ext",
    "tiktoken_ext.openai_public",
    # anyio's asyncio backend is selected by name at runtime.
    "anyio._backends._asyncio",
    # 挂载运行 (attach): global hotkey + clipboard round-trip. Both are pure
    # Python but import their platform backends lazily inside functions, so
    # Analysis would otherwise miss them.
    "keyboard",
    "pyperclip",
    # 挂载图标 RGBA 渲染 (attach.render / attach.layered, 0.3.8+): Pillow
    # paints the true-alpha Fairy Eye frames pushed through the Win32 layered
    # window. Analysis does catch the function-level probe, but the runtime
    # dependency is too easy to lose silently — pin the modules explicitly.
    "PIL",
    "PIL.Image",
    "PIL.ImageChops",
    "PIL.ImageDraw",
    "PIL.ImageEnhance",
]
hiddenimports += [
    module
    for module in collect_submodules("uvicorn")
    # The gunicorn bridge is unused here and imports gunicorn at module level.
    if not module.startswith("uvicorn.workers")
]

# Test-only and GUI toolkits that would otherwise be pulled in by transitive
# imports. numpy is deliberately absent: tiktoken's core is the Rust extension,
# so nothing here needs it.
# tkinter is NOT excluded — 挂载运行's floating prediction card uses it.
excludes = [
    "matplotlib",
    "pandas",
    "IPython",
    "PyQt5",
    "PySide2",
    "pytest",
    "_pytest",
    "respx",
]

a = Analysis(
    [str(SERVER / "main.py")],
    pathex=[str(SERVER)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    # No console window — errors go to logs/nextframe.log, and an unhandled
    # startup crash still raises a message box so it is not silently dead.
    console=False,
    disable_windowed_traceback=False,
    # Fairy 图标（assets/fairy/，粉丝向原创，见 assets/fairy/README.md）。
    icon=str(ROOT / "assets" / "fairy" / "fairy-icon.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=NAME,
)
