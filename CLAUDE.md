# Naukri Job Assistant: instructions for Claude

A Windows desktop app that searches Naukri, scores jobs against the user's resume, answers screening
questions with Gemini and applies on their behalf. It is meant to be shared with other job seekers.
Read `docs/PROJECT_BRIEF.md` for where the work stands and what comes next, and
`naukri-features-notes.txt` for the owner's own feature list.

## How to work with the owner

- Write in plain, simple language. Explain what something means for the app, not how it is built.
- Never change the core automation workflow (search, match, answer, apply, track). Fix it and make it
  better, but keep it doing the same job the same way. Do not lecture about Naukri's terms of use: the
  owner has accepted that risk.
- Measure before claiming. A gate passes only with evidence (a test, a timing, a screenshot).
  Report what was not tested as plainly as what was.

## Safety rules for testing

- Never type the owner's Naukri or Google password. The owner logs in themselves through the
  "Naukri session" row on the Dashboard; the app keeps the session in its own browser profile.
- The owner's real data lives in `%LOCALAPPDATA%\NaukriJobAssistant`. Back it up before any build
  touches it, and never run two copies of the app on it at once.
- Never operate or close a copy of the app you did not start. Test copies get their own folder:
  set `NAUKRI_DATA_DIR` to a scratch directory.
- Start with dry runs. A live run sends real applications to real employers in the owner's name:
  ask first every time, and cap it (for example 2 jobs). Check the mode: saved settings may say
  "Live apply".
- Creating an account on a company site needs the owner's yes for each site. Passwords and
  verification codes stay with the owner.
- Do not push, open a pull request or publish a release without the owner's yes. The repository
  (JoelNada/Naukri-Job-Assistant) is public and owned by Joel; the owner has write access.

## Commands

Set up (Python 3.13, Node 22 or newer):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.txt
npm --prefix ui ci
npm --prefix ui run build
```

Check everything CI checks:

```powershell
.\.venv\Scripts\ruff.exe check --select E9,F,B006,B023 .
.\.venv\Scripts\mypy.exe
.\.venv\Scripts\coverage.exe run -m unittest discover -t . -s tests
.\.venv\Scripts\coverage.exe report --include="core/*" --fail-under=80
```

- Every crash point, slow: set `ALL_STEPS=1` and run `tests.test_stop_and_recovery.TestRecovery`.
- Package the app: `.\.venv\Scripts\python.exe -m PyInstaller --noconfirm build_exe.spec`. The
  installer needs Inno Setup; see `scripts/build_installer.ps1`.
- Change a package version: edit `requirements.in` or `requirements-dev.in`, then run the command at
  the top of the matching `.txt` file.

## Map

- `gui_app.py`: the window and the `Api` class the interface calls.
- `core/runner.py`: one run from start to finish; `core/stopping.py`: lets Stop act mid-job.
- `core/background.py`: one run without the window (daily run, `main.py`); `core/schedule.py`: switches
  the daily run on and off in Windows or Linux.
- `core/ai.py`: the only place that sends Gemini requests; it paces them and waits out short limits.
- `core/job_scraper.py` (search), `core/resume_matcher.py` (match score), `core/questionnaire.py`
  (answers), `core/applier.py` (opening a job, filling and submitting).
- `core/tracker.py`: job history in `applied_jobs.json`. Each application is written down before
  Apply is clicked, so a crash never loses one or applies twice.
- `core/gmail.py` (Connect Gmail, send), `core/email_templates.py` and `core/notifier.py` (the daily summary
  and welcome emails), `core/admins.py` (who sees the admin page). See `docs/EMAIL_AND_ADMIN.md`.
- `ui/src`: React interface, built into one file `ui/dist/index.html`. `ui/emails`: the email designs, built
  into `assets/emails` with `npm --prefix ui run emails`.
- `tests/fake_naukri.py`: a stand-in for Naukri used by the stop and crash tests.

## Rules the code already keeps

- An answer the user has not confirmed is never sent: personal facts come only from the profile,
  numbers must be exactly one number, every ticked option must exist, otherwise the job is skipped.
- A daily run is a dry run unless the user chose live applying for the schedule itself.
- "Applied" counts only when Naukri confirms it; anything else is "Not confirmed" and still counts
  towards the daily limit.
- Secrets go to Windows Credential Manager, never to files or logs.
