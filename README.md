# Naukri Job Assistant

A Windows desktop application for automating Naukri.com job search, profile refresh, and Direct Apply workflows using your local Chrome/Edge browser and Google Gemini AI (BYOK).

## Features

- **Dashboard**: Start and stop runs, change search and limits, and see activity, pipeline stages, interviews and recent applications in one place.
- **Track every application**: Move jobs from saved to offer, schedule interviews, add applications you sent yourself, and export to CSV.
- **Uses your own Chrome or Edge**: Runs in a separate browser profile over a private connection, with no debugging port and no bundled Chromium.
- **Gemini AI Auto-Fill & Questionnaire Solver**:
  - Extracts candidate profile & search keywords directly from your `.pdf` or `.docx` resume (including scanned/Canva PDFs via Gemini).
  - Answers screening drawer questions (text, radio, checkbox, dropdown) using your profile and resume context.
  - Automatically handles resume upload prompts (clicking *"I'll do it later"* when present or uploading your resume file).
- **Run history and full log**: See what each run did and filter its log.
- **Dry Run by Default & Daily Cap**: Dry run makes no changes on Naukri. Live runs ask for confirmation, and the cap applies across all runs in a day.
- **Private by Design**: Your API key and email password are kept in Windows Credential Manager. Your Naukri password is never seen by the app.
- **Honest Answers**: Salary, notice period and relocation questions are answered only from details you entered. Otherwise the job is skipped.
- **Update notices**: Tells you when a new version is released and shows what changed after you update.
- **Email Summaries**: Optional SMTP summary notifications after each run.

## Project Structure

```text
├── gui_app.py              # Desktop window and the bridge the interface calls
├── ui/                     # Interface (React, TypeScript, Tailwind), built into one HTML file
├── main.py                 # CLI entry point (--dry-run, --live, --limit, --headed, --skip-refresh)
├── config.py               # Runtime configuration, paths, and Gemini model options
├── core/
│   ├── browser.py          # Chrome/Edge launch, login window, and session verification
│   ├── runner.py           # Background run: search, apply, record, summarise
│   ├── insights.py         # Dashboard and analytics figures
│   ├── updates.py          # App version and the check for new releases
│   ├── settings_form.py    # Settings validation
│   ├── job_export.py       # Job history labels and CSV export
│   ├── job_scraper.py      # Naukri search pagination and job deduplication
│   ├── applier.py          # Direct Apply & questionnaire drawer automation
│   ├── questionnaire.py    # Resume text extraction & Gemini AI Q&A solver
│   ├── profile_refresher.py# Automated Naukri profile refresh
│   ├── stopping.py         # Lets Stop interrupt a run in the middle of a job
│   ├── tracker.py          # Local JSON job application history & daily cap tracking
│   └── notifier.py         # SMTP email summary notifications
├── assets/                 # App icon (.png / .ico)
├── build_exe.spec          # PyInstaller packaging spec
└── installer.iss           # Inno Setup 6 Windows installer script
```

## Getting Started (From Source)

1. **Create & activate a virtual environment**:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. **Build the interface** (needs [Node.js](https://nodejs.org) 22 or newer; repeat after changing `ui/`):
   ```powershell
   npm --prefix ui ci
   npm --prefix ui run build
   ```
3. **Run the desktop app**:
   ```powershell
   python gui_app.py
   ```
4. **Or run via CLI**. Log in once with `python save_session.py`, then try a dry run. Add `--live` instead of `--dry-run` to submit real applications:
   ```powershell
   python main.py --dry-run --limit 2 --headed --skip-refresh
   ```

## Running the Tests

Tests use invented data and local mock pages. Google Chrome or Microsoft Edge must be installed. Build the interface first, or its tests are skipped.

```powershell
python -m unittest discover -t . -s tests
```

GitHub also checks types, lint, test coverage, known vulnerabilities and leaked passwords on every pull request. To run those checks yourself, install `requirements-dev.txt` and see `.github/workflows/ci.yml`.

Package versions are locked. To change one, edit `requirements.in` or `requirements-dev.in`, then run the command at the top of the matching `.txt` file.

## Building the Windows Installer

1. **Build the interface** as above, then **the executable** with PyInstaller:
   ```powershell
   .\.venv\Scripts\pyinstaller.exe build_exe.spec --noconfirm
   ```
2. **Compile the installer** with Inno Setup 6:
   ```powershell
   & "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" installer.iss
   ```
   Output: `dist_installer\NaukriJobAssistant_Setup.exe`

## Releasing a New Version

The app looks at this repository's latest GitHub release when it opens and every six hours. Users get a notice only when a release is newer than their version; pushing code alone does not notify anyone.

1. Change the number in `VERSION`, for example to `2.1.0`.
2. Describe what changed in `ui/src/whatsNew.ts`. Users see this as a short tour after they update.
3. Build the installer as above.
4. Create a GitHub release with the tag `v2.1.0`, short notes, and `NaukriJobAssistant_Setup.exe` attached under exactly that name. The repository must be public for users to be notified.
