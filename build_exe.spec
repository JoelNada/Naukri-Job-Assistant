# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Naukri Job Search & Application Assistant (no bundled Chromium, no personal data)."""

from PyInstaller.utils.hooks import collect_all

playwright_datas, playwright_binaries, playwright_hidden = collect_all("playwright")
stealth_datas, stealth_binaries, stealth_hidden = collect_all("playwright_stealth")
genai_datas, genai_binaries, genai_hidden = collect_all("google.genai")
pypdf_datas, pypdf_binaries, pypdf_hidden = collect_all("pypdf")
ctk_datas, ctk_binaries, ctk_hidden = collect_all("customtkinter")

a = Analysis(
    ["gui_app.py"],
    pathex=[],
    binaries=playwright_binaries + stealth_binaries + genai_binaries + pypdf_binaries + ctk_binaries,
    datas=playwright_datas + stealth_datas + genai_datas + pypdf_datas + ctk_datas + [
        ("assets/app_icon.ico", "assets"),
        ("assets/app_icon.png", "assets"),
    ],
    hiddenimports=[
        "playwright.sync_api",
        "playwright_stealth",
        "google.genai",
        "pypdf",
        "rapidfuzz",
        "customtkinter",
        "PIL",
    ]
    + playwright_hidden
    + stealth_hidden
    + genai_hidden
    + pypdf_hidden
    + ctk_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "profile_data",
        "save_session",
        "pytest",
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NaukriJobAssistant",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon="assets/app_icon.ico",
    disable_windowed_traceback=False,
    argv_emulation=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="NaukriJobAssistant",
)
