# Naukri Job Assistant — Project & Release Reference

- **Repo**: `e:\naukri_automation_antigravity`
- **Architecture**: React frontend (`ui/`) + Python backend (`core/`, `gui_app.py`) packaged with PyInstaller + Inno Setup (`scripts/build_installer.ps1`).
- **Tests**: `.venv\Scripts\python.exe -m pytest -q` (includes Playwright UI tests in `tests/test_gui.py`).

## Automated GitHub Releases (`.github/workflows/ci.yml`)
- **Every push to `main` / `claude/**` and PRs**: runs tests, database checks, and builds/smoke-tests `NaukriJobAssistant_Setup.exe` (and `.deb` packages) as **workflow artifacts**.
- **Version tag push (`v*`)**: when a tag matching `VERSION` (e.g., `v2.0.0`) is pushed, GitHub Actions automatically creates a **GitHub Release** and attaches `NaukriJobAssistant_Setup.exe` (and `.deb` files), which the README download button points to.
  ```powershell
  git push origin main
  git tag v2.0.0
  git push origin v2.0.0
  ```
