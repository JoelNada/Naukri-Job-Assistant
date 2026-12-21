# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Naukri Job Search & Application Assistant (no bundled Chromium, no personal data)."""

import os
import sys

from PyInstaller.utils.hooks import collect_all

playwright_datas, playwright_binaries, playwright_hidden = collect_all("playwright")
keyring_datas, keyring_binaries, keyring_hidden = collect_all("keyring")
genai_datas, genai_binaries, genai_hidden = collect_all("google.genai")
pypdf_datas, pypdf_binaries, pypdf_hidden = collect_all("pypdf")
jinja_datas, jinja_binaries, jinja_hidden = collect_all("jinja2")
# The Google sign-in client for "Connect Gmail". Kept out of git; without it the button explains it is not set up.
gmail_client = [("assets/google_oauth_client.json", "assets")] if os.path.exists("assets/google_oauth_client.json") else []

if sys.platform == "win32":
    system_hidden = ["keyring.backends.Windows", "clr"]
else:
    system_hidden = ["keyring.backends.SecretService", "secretstorage", "jeepney", "webview.platforms.qt"]

a = Analysis(
    ["gui_app.py"],
    pathex=[],
    binaries=playwright_binaries + keyring_binaries + genai_binaries + pypdf_binaries,
    datas=gmail_client + jinja_datas + playwright_datas + keyring_datas + genai_datas + pypdf_datas + [
        ("assets/app_icon.ico", "assets"),
        ("assets/app_icon.png", "assets"),
        ("assets/emails", "assets/emails"),
        ("ui/dist/index.html", "ui/dist"),
        ("VERSION", "."),
    ],
    hiddenimports=[
        "playwright.sync_api",
        "google.genai",
        "pypdf",
        "rapidfuzz",
        "webview",
        "core.background",
        "core.form_filler",
        "core.portals.base",
        "core.portals.registry",
        "core.portals.naukri",
        "core.portals.foundit",
        "core.portals.instahyre",
        "core.portals.cutshort",
        "core.portals.indeed",
    ]
    + system_hidden
    + playwright_hidden
    + keyring_hidden
    + genai_hidden
    + pypdf_hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "profile_data",
        "save_session",
        "pytest",
        "tkinter",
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
