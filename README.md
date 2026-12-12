# Naukri Job Assistant

A Windows desktop app that searches Naukri.com for you, checks each job against your resume, answers the application questions with Google Gemini, applies, and keeps track of every application until you get an offer.

It runs on your own PC, in your own Chrome or Edge, with your own Gemini API key. Nothing is sent anywhere else.

> **Version 2.0.0** · Windows 10 or 11 · Google Chrome or Microsoft Edge · a free [Gemini API key](https://aistudio.google.com/apikey)

## Quick start (for job seekers)

1. Download `NaukriJobAssistant_Setup.exe` from the [latest release](https://github.com/JoelNada/Naukri-Job-Assistant/releases/latest) and install it.
2. Open the app. In **Settings**, add your resume (`.pdf` or `.docx`), your profile details and your Gemini API key.
3. On the **Dashboard**, click the **Naukri session** row and sign in to Naukri yourself in the window that opens.
4. Press **Start** for a **dry run**. It searches and scores jobs but applies to nothing, so you can check the results first.
5. When you are happy, switch to **Live apply**. The app asks you to confirm and never applies to more jobs a day than your daily limit (35 by default).

## How a run works

1. **Search.** Opens Naukri with your keywords and filters and collects new jobs, skipping ones you have seen before.
2. **Match.** Scores each job against your resume and skips the ones below your minimum score.
3. **Answer.** Fills in screening questions from your profile, with Gemini's help for the rest. If an answer would have to be guessed, the job is skipped instead.
4. **Apply.** Clicks Apply. Each application is written down *before* the click, so a crash never loses one or applies twice. It counts as **Applied** only when Naukri confirms it.
5. **Track.** Moves the job into **Applications**, where you take it from Applied to Interview to Offer. Anything it could not finish goes to **Action required**.

Press **Stop** at any time: the app stops in the middle of the current job, safely.

## What it does

The app follows one simple flow: **search, match, answer, apply, track**.

| Page | What you do there |
| --- | --- |
| **Dashboard** | Start or stop a run, see today's progress, your pipeline, upcoming interviews and recent applications. |
| **Action required** | Jobs the app could not finish, each with the reason. Jobs that stopped because your Gemini limit ran out are listed first, with a direct **Apply on Naukri** link and an **I applied** button. Jobs that must be applied for on the company's own site are listed here too. |
| **Applications** | Every job, from saved to offer. Change a stage, add jobs you applied for yourself, export to CSV. |
| **Automation** | Run history and the full log of each run. |
| **Interviews** | Your scheduled interviews and an AI preparation kit for each one. |
| **Analytics** | How your applications are doing over time. |
| **Settings** | Your profile, resume, Gemini key, email summaries and search limits. |

### Highlights

- **Reads your resume.** Takes your profile and search keywords from a `.pdf` or `.docx` resume, including scanned or Canva PDFs.
- **Answers screening questions** (text, radio, checkbox, dropdown) from your profile and resume.
- **Honest answers only.** Salary, notice period and relocation are answered only from details you entered. If they are missing, the job is skipped.
- **Handles a used-up Gemini key.** When Gemini says the limit is reached, the app stops calling it for the rest of the run and moves the remaining jobs to **Action required** with the reason. They are not counted against your daily cap and are tried again on the next run.
- **Interview prep.** When you move a job to **Interview**, the app writes a preparation kit from the job description and your resume: likely questions with points to cover, topics to revise, and questions to ask the interviewer. It never invents experience you don't have. You can make it again at any time.
- **Dry run by default.** A dry run changes nothing on Naukri. Live runs ask you to confirm, and a daily cap applies across all runs.
- **Private by design.** Your Gemini key and email password are kept in Windows Credential Manager. The app never sees your Naukri password: you sign in yourself in the browser window.
- **Uses your own Chrome or Edge** in a separate profile, with no debugging port and no bundled Chromium.
- **Email summaries** after each run, if you want them.
- **Update notices** when a new version is released, with a short tour of what changed.

## Project structure

```text
├── gui_app.py               # Desktop window and the bridge the interface calls
├── main.py                  # Command line runner (--dry-run, --live, --limit, --headed, --skip-refresh)
├── save_session.py          # Sign in to Naukri once for the command line runner
├── config.py                # Settings, file locations and Gemini model options
├── ui/                      # Interface (React, TypeScript, Tailwind), built into one HTML file
├── core/
│   ├── browser.py           # Starts Chrome or Edge, the sign-in window and session checks
│   ├── runner.py            # One run: search, apply, record, summarise
│   ├── job_scraper.py       # Naukri search pages and removing duplicate jobs
│   ├── resume_matcher.py    # Scores how well a job matches your resume
│   ├── applier.py           # Direct Apply and the questions drawer
│   ├── questionnaire.py     # Resume text and the Gemini question solver (with limit detection)
│   ├── interview_prep.py    # AI interview preparation kits
│   ├── profile_refresher.py # Keeps your Naukri profile fresh
│   ├── tracker.py           # Application history, stages and the daily cap
│   ├── insights.py          # Dashboard and analytics figures
│   ├── job_export.py        # Status labels and CSV export
│   ├── settings_form.py     # Checks the settings form
│   ├── secret_store.py      # Windows Credential Manager
│   ├── file_access.py       # Retries reading and saving files another program has open
│   ├── stopping.py          # Lets Stop interrupt a run in the middle of a job
│   ├── notifier.py          # Email summaries
│   └── updates.py           # App version and new release check
├── supabase/migrations/     # Database for the planned online accounts (not used by the app yet)
├── docs/                    # Project brief and the plan for online accounts
├── tests/                   # Automated tests with invented data and mock pages
├── build_exe.spec           # PyInstaller packaging
└── installer.iss            # Windows installer (Inno Setup 6)
```

## Run it from source

You need Python 3.13 and [Node.js](https://nodejs.org) 22 or newer.

1. **Create a virtual environment and install packages** (versions are locked and checked by hash):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install --require-hashes -r requirements.txt
   ```
   Developers who want the test and lint tools use `requirements-dev.txt` instead.
2. **Build the interface** (needs [Node.js](https://nodejs.org) 22 or newer; do this again after changing `ui/`):
   ```powershell
   npm --prefix ui ci
   npm --prefix ui run build
   ```
3. **Open the app:**
   ```powershell
   python gui_app.py
   ```
4. **Or use the command line.** Sign in once with `python save_session.py`, then try a dry run. Use `--live` instead of `--dry-run` to send real applications:
   ```powershell
   python main.py --dry-run --limit 2 --headed --skip-refresh
   ```

You need a Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey). Add it in **Settings**.

## Where your data lives

Everything the app saves (settings, application history, logs and the browser profile with your Naukri session) is in `%LOCALAPPDATA%\NaukriJobAssistant` on your PC. Uninstalling the app keeps it, so updates never lose your history. Secrets (Gemini key, email password) are in Windows Credential Manager, never in these files.

To try the app without touching your real data, set `NAUKRI_DATA_DIR` to another folder before starting it.

## Troubleshooting

| What you see | What to do |
| --- | --- |
| **Naukri session** shows signed out | Click the row and sign in again in the window that opens. Naukri ends sessions after a while. |
| Many jobs in **Action required** saying the Gemini limit was reached | Your free Gemini quota ran out for the day. Apply to them with **Apply on Naukri**, or wait: they are tried again on the next run. |
| A job was skipped for "missing details" | Fill in salary, notice period or location in **Settings** so the app can answer honestly. |
| A job says **Not confirmed** | Naukri did not show its success message. Check the job on Naukri. It still counts towards your daily limit. |
| The window opens blank | When running from source, build the interface first (`npm --prefix ui run build`). |

## Tests

The tests use invented data and local mock pages, never the real Naukri. Google Chrome or Microsoft Edge must be installed. Build the interface first, or its tests are skipped.

```powershell
python -m unittest discover -t . -s tests
```

GitHub also checks types, lint, test coverage, known vulnerabilities and leaked passwords on every pull request. To run those checks yourself, install `requirements-dev.txt` and follow `.github/workflows/ci.yml`.

Package versions are locked. To change one, edit `requirements.in` or `requirements-dev.in`, then run the command at the top of the matching `.txt` file.

## Build the Windows installer

1. **Build the interface** as above, then **the app** with PyInstaller:
   ```powershell
   .\.venv\Scripts\pyinstaller.exe build_exe.spec --noconfirm
   ```
2. **Make the installer** with Inno Setup 6:
   ```powershell
   & "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" installer.iss
   ```
   It is saved as `dist_installer\NaukriJobAssistant_Setup.exe`.

## Release a new version

The app checks this repository's latest GitHub release when it opens and every six hours. People are told only when a release is newer than their version. Pushing code alone tells no one.

1. Change the number in `VERSION`, for example to `2.1.0`.
2. Describe what changed in `ui/src/whatsNew.ts`. People see this as a short tour after they update.
3. Build the installer as above.
4. Create a GitHub release with the tag `v2.1.0`, short notes, and `NaukriJobAssistant_Setup.exe` attached under exactly that name. The repository must be public for people to be told.

## What's next: online accounts

The plan is to let many people use the app with their own account, while the automation keeps running on each person's PC. Accounts, settings and application history would be stored in Supabase (Postgres with sign-in), protected so each person can only see their own rows. Gemini keys and Naukri sessions stay on the PC.

The database is ready in `supabase/migrations/`. Sign-in and sync are not built yet. See [docs/SAAS_PLAN.md](docs/SAAS_PLAN.md) for the steps.
