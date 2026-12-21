<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/hero-dark.svg">
    <img src="docs/readme/hero-light.svg" alt="Naukri Job Assistant: finds jobs on Naukri, checks them against your resume, answers the screening questions and applies for you" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/JoelNada/Naukri-Job-Assistant/releases/latest"><img src="https://img.shields.io/github/v/release/JoelNada/Naukri-Job-Assistant?style=flat-square&logo=github&label=Version&color=0d5c4a&labelColor=0a4639" alt="Latest version"></a>
  <a href="https://github.com/JoelNada/Naukri-Job-Assistant/releases"><img src="https://img.shields.io/github/downloads/JoelNada/Naukri-Job-Assistant/total?style=flat-square&logo=windows&label=Downloads&color=f2b134&labelColor=0a4639" alt="Total downloads"></a>
  <a href="https://github.com/JoelNada/Naukri-Job-Assistant/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/JoelNada/Naukri-Job-Assistant/ci.yml?style=flat-square&logo=githubactions&logoColor=white&label=Tests&color=0d5c4a&labelColor=0a4639" alt="Tests"></a>
  <a href="https://github.com/JoelNada/Naukri-Job-Assistant/stargazers"><img src="https://img.shields.io/github/stars/JoelNada/Naukri-Job-Assistant?style=flat-square&logo=github&color=f2b134&labelColor=0a4639" alt="Stars"></a>
</p>

<p align="center">
  Your job search on autopilot, without giving your passwords to anyone.<br>
  <strong>It runs on your own PC, in your own Chrome or Edge, with your own Gemini key.</strong>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/chips-dark.svg">
    <img src="docs/readme/chips-light.svg" alt="Windows 10 and 11, ChromeOS, Python 3.13, React and Tailwind, Google Gemini, dry run first, no passwords stored" height="40">
  </picture>
</p>

<br>

<p align="center">
  <a href="https://github.com/JoelNada/Naukri-Job-Assistant/releases/latest/download/NaukriJobAssistant_Setup.exe">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/readme/download-dark.svg">
      <img src="docs/readme/download-light.svg" alt="Download for Windows" width="320">
    </picture>
  </a>
  <a href="https://github.com/JoelNada/Naukri-Job-Assistant/releases/latest/download/naukri-job-assistant_amd64.deb">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/readme/download-chromeos-dark.svg">
      <img src="docs/readme/download-chromeos-light.svg" alt="Download for Linux" width="320">
    </picture>
  </a>
  <br>
  <sub>
    <a href="https://github.com/JoelNada/Naukri-Job-Assistant/releases/latest/download/naukri-job-assistant_amd64.deb">Linux x64 (.deb)</a> ·
    <a href="https://github.com/JoelNada/Naukri-Job-Assistant/releases/latest/download/naukri-job-assistant_arm64.deb">Linux ARM64 (.deb)</a> ·
    <a href="#install-on-linux--chromeos">Linux install guide</a> ·
    <a href="#install">How to install</a> ·
    <a href="https://github.com/JoelNada/Naukri-Job-Assistant/releases">All versions</a> ·
    <a href="#screenshots">Screenshots</a> ·
    <a href="#run-it-from-source">Run from source</a>
  </sub>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/divider-dark.svg">
    <img src="docs/readme/divider-light.svg" alt="" width="100%">
  </picture>
</p>

## <img src="docs/readme/step-1.svg" height="26" align="top"> Install

> **You need:** Windows 10 or 11 with Google Chrome or Microsoft Edge, or [Linux / ChromeOS](#install-on-linux--chromeos) · a free [Gemini API key](https://aistudio.google.com/apikey)

1. **Download** [`NaukriJobAssistant_Setup.exe`](https://github.com/JoelNada/Naukri-Job-Assistant/releases/latest/download/NaukriJobAssistant_Setup.exe) from the latest release.
2. **Run it.** The installer needs no admin rights. If Windows shows *"Windows protected your PC"*, click **More info**, then **Run anyway**. This appears because the installer is not code-signed yet.
3. **Open the app.** In **Settings**, add your resume (`.pdf` or `.docx`), your profile details (or click **Fill from resume**), and your Gemini API key.
4. **Pick your job portal & sign in.** Under **Dashboard › Search & limits › Job portal**, choose one portal at a time: **Naukri** (default), **Foundit**, **Instahyre**, **Cutshort**, or **Indeed**. Click **Log in** — the app never sees your passwords, keeps the login window open, and lets you press **Start automation** directly once signed in.
5. **Press Start for a dry run.** It searches, filters (skipping cross-portal duplicates and any blocked companies/title words), and scores jobs without applying, so you can check the results first.
6. **Switch to Live apply** when you are happy. The app asks you to confirm and respects per-portal daily limits.

### Supported job portals

| Portal | Discovery | Default daily cap | Profile refresh | Login |
|---|---|---|---|---|
| **Naukri** (default) | Keyword × city search | 35/day | Yes | Built-in browser |
| **Foundit** | Keyword × city + freshness search | 25/day | Yes | Normal Chrome/Edge |
| **Instahyre** | Curated feed + local keyword/city filter | 15/day | — | Built-in browser |
| **Cutshort** | Hybrid (curated matches + search) | 15/day | — | Normal Chrome/Edge |
| **Indeed (`in.indeed.com`)** | Search + SmartApply multi-step wizard | 15/day | — | Normal Chrome/Edge |

- **Cross-portal deduplication:** Automatically skips the same company + role if you already applied on another portal within the last 30 days (configurable under **Advanced portal limits**).
- **Fault isolation:** If one portal logs out or asks for verification (such as Cloudflare/CAPTCHA), only that portal stops while the remaining enabled portals continue.
- **Answer & remember:** Unknown screening questions appear on **Action required** with an inline input so you can answer once and save it for future runs.
- **CLI multi-portal login:** Run `python main.py --login --portal foundit` (or `--portal all` for every enabled portal).

The app tells you when a new version is out. Installing it over the old one keeps your settings and history.

**Run it every day by itself.** On the **Automation** page, switch on **Run every day** and pick a time. It works while the app is closed, as long as the computer is on and you are signed in. It only checks jobs until you choose **Live apply** there.

### Install on Linux / ChromeOS

Works on Ubuntu, Debian, Linux Mint, and Chromebooks with Linux enabled.

- **Direct downloads:** [x64 (`.deb`)](https://github.com/JoelNada/Naukri-Job-Assistant/releases/latest/download/naukri-job-assistant_amd64.deb) · [ARM64 (`.deb`)](https://github.com/JoelNada/Naukri-Job-Assistant/releases/latest/download/naukri-job-assistant_arm64.deb)
- **Or install with one command** (auto-picks your CPU architecture and installs Chromium dependencies):
  1. On a Chromebook, turn on Linux first: **Settings › About ChromeOS › Linux development environment › Set up**.
  2. Open **Terminal** (on a Chromebook, choose **Penguin**), paste this and press Enter:
     ```bash
     cd ~ && sudo apt update && curl -fLO "https://github.com/JoelNada/Naukri-Job-Assistant/releases/latest/download/naukri-job-assistant_$(dpkg --print-architecture).deb" && sudo apt install -y "./naukri-job-assistant_$(dpkg --print-architecture).deb"
     ```
  3. Open **Naukri Job Assistant** from your app list, then continue from step 3 above.

To update on Linux, click **Update now** in the app when notified, or run the same command again. A daily run works only while Linux is running.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/divider-dark.svg">
    <img src="docs/readme/divider-light.svg" alt="" width="100%">
  </picture>
</p>

## <img src="docs/readme/step-2.svg" height="26" align="top"> How a run works

Every run follows the same five steps: **search, match, answer, apply, track**.

<table>
  <tr>
    <td width="20%" valign="top"><strong>1 · Search</strong><br><sub>Opens Naukri with your keywords and filters and collects new jobs, skipping ones you have seen before.</sub></td>
    <td width="20%" valign="top"><strong>2 · Match</strong><br><sub>Scores each job against your resume and skips the ones below your minimum score.</sub></td>
    <td width="20%" valign="top"><strong>3 · Answer</strong><br><sub>Fills in screening questions from your profile, with Gemini's help for the rest. If an answer would be a guess, the job is skipped.</sub></td>
    <td width="20%" valign="top"><strong>4 · Apply</strong><br><sub>Writes the job down, then clicks Apply. It counts as <b>Applied</b> only when Naukri confirms it.</sub></td>
    <td width="20%" valign="top"><strong>5 · Track</strong><br><sub>Moves the job into <b>Applications</b>, where you take it from Applied to Interview to Offer.</sub></td>
  </tr>
</table>

Press **Stop** at any time: the app stops in the middle of the current job, safely. Because each application is written down *before* the click, a crash never loses one or applies twice.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/divider-dark.svg">
    <img src="docs/readme/divider-light.svg" alt="" width="100%">
  </picture>
</p>

## <img src="docs/readme/step-3.svg" height="26" align="top"> Features

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/readme/feature-resume.svg" width="56" alt=""><br>
      <strong>Reads your resume</strong><br>
      Takes your profile and search keywords from a <code>.pdf</code> or <code>.docx</code> resume, including scanned or Canva PDFs, and scores every job against it.<br><br>
      <code>PDF</code> <code>Word</code> <code>Match score</code>
    </td>
    <td width="50%" valign="top">
      <img src="docs/readme/feature-answers.svg" width="56" alt=""><br>
      <strong>Answers screening questions</strong><br>
      Text, radio, checkbox and dropdown questions are filled from your profile and resume, with Google Gemini for the rest.<br><br>
      <code>Gemini</code> <code>Text</code> <code>Radio</code> <code>Dropdown</code>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/readme/feature-honest.svg" width="56" alt=""><br>
      <strong>Honest answers only</strong><br>
      Salary, notice period and relocation come only from details you entered. Numbers must be one exact number and every ticked option must exist, or the job is skipped instead.<br><br>
      <code>No guessing</code> <code>Skip, don't invent</code>
    </td>
    <td width="50%" valign="top">
      <img src="docs/readme/feature-limit.svg" width="56" alt=""><br>
      <strong>Action required</strong><br>
      Jobs the app could not finish land here with the reason. When your Gemini limit runs out, the rest of the run moves here with an <b>Apply on Naukri</b> link, and they are tried again next time.<br><br>
      <code>Gemini limit</code> <code>Company sites</code> <code>I applied</code>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/readme/feature-interview.svg" width="56" alt=""><br>
      <strong>Interview prep</strong><br>
      Move a job to <b>Interview</b> and the app writes a kit from the job description and your resume: likely questions with points to cover, topics to revise and questions to ask. It never invents experience you don't have.<br><br>
      <code>Likely questions</code> <code>Revise list</code> <code>Calendar</code>
    </td>
    <td width="50%" valign="top">
      <img src="docs/readme/feature-dryrun.svg" width="56" alt=""><br>
      <strong>Dry run by default</strong><br>
      A dry run changes nothing on Naukri. Live runs ask you to confirm, and one daily cap applies across all runs, so the app can never go on a spree.<br><br>
      <code>Dry run</code> <code>Daily cap</code> <code>Safe stop</code>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/readme/feature-private.svg" width="56" alt=""><br>
      <strong>Private by design</strong><br>
      Your Gemini key and Gmail sign-in live in Windows Credential Manager. Gmail is connected with Google's own sign-in and can only send your summaries; the app cannot read your mail. You sign in to Naukri yourself, in your own Chrome or Edge, in a separate profile with no debugging port.<br><br>
      <code>Credential Manager</code> <code>No passwords</code> <code>Local data</code>
    </td>
    <td width="50%" valign="top">
      <img src="docs/readme/feature-track.svg" width="56" alt=""><br>
      <strong>Tracks every application</strong><br>
      A pipeline from saved to offer, run history with full logs, analytics over 7, 30 and 90 days, CSV export, a Gmail summary of each day's applications, and update notices with a short tour of what changed.<br><br>
      <code>Pipeline</code> <code>Analytics</code> <code>CSV</code> <code>Email</code>
    </td>
  </tr>
</table>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/divider-dark.svg">
    <img src="docs/readme/divider-light.svg" alt="" width="100%">
  </picture>
</p>

## <img src="docs/readme/step-4.svg" height="26" align="top"> Screenshots

<p align="center">
  <img src="docs/readme/screenshots/dashboard.jpg" alt="Dashboard: applications, interviews and offers, the pipeline, automation control and upcoming interviews" width="100%">
  <br><sub>Dashboard</sub>
</p>

<table>
  <tr>
    <td width="50%" align="center"><img src="docs/readme/screenshots/action-required.jpg" alt="Action required: jobs that stopped at the Gemini limit, each with Apply on Naukri" width="100%"><br><sub>Action required</sub></td>
    <td width="50%" align="center"><img src="docs/readme/screenshots/applications.jpg" alt="Applications: every job with its match score, stage and date" width="100%"><br><sub>Applications</sub></td>
  </tr>
  <tr>
    <td width="50%" align="center"><img src="docs/readme/screenshots/interviews.jpg" alt="Interviews: an AI interview kit with likely questions" width="100%"><br><sub>Interview prep</sub></td>
    <td width="50%" align="center"><img src="docs/readme/screenshots/automation.jpg" alt="Automation: run controls and run history" width="100%"><br><sub>Automation</sub></td>
  </tr>
  <tr>
    <td width="50%" align="center"><img src="docs/readme/screenshots/analytics.jpg" alt="Analytics: applications over time and outcomes" width="100%"><br><sub>Analytics</sub></td>
    <td width="50%" align="center"><img src="docs/readme/screenshots/settings.jpg" alt="Settings: Gemini key, resume and profile details" width="100%"><br><sub>Settings</sub></td>
  </tr>
</table>

<p align="center"><sub>Screenshots use invented demo data.</sub></p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/divider-dark.svg">
    <img src="docs/readme/divider-light.svg" alt="" width="100%">
  </picture>
</p>

## <img src="docs/readme/step-5.svg" height="26" align="top"> Pages at a glance

| Page | What you do there |
| --- | --- |
| **Dashboard** | Start or stop a run, see today's progress, your pipeline, upcoming interviews and recent applications. |
| **Action required** | Jobs the app could not finish, each with the reason. Gemini-limit jobs come first, with **Apply on Naukri** and **I applied** buttons. Jobs that must be applied for on the company's own site are here too. |
| **Applications** | Every job, from saved to offer. Change a stage, add jobs you applied for yourself, export to CSV. |
| **Automation** | Run history and the full log of each run. |
| **Interviews** | Your scheduled interviews and an AI preparation kit for each one. |
| **Analytics** | How your applications are doing over time. |
| **Settings** | Your profile, resume, Gemini key, email summaries and search limits. |

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/divider-dark.svg">
    <img src="docs/readme/divider-light.svg" alt="" width="100%">
  </picture>
</p>

## <img src="docs/readme/step-6.svg" height="26" align="top"> Where your data lives

Everything the app saves (settings, application history, logs and the browser profile with your Naukri session) is in `%LOCALAPPDATA%\NaukriJobAssistant` on your PC, or in `~/.naukri_job_assistant` on a Chromebook. Uninstalling the app keeps it, so updates never lose your history. Secrets (Gemini key, Gmail sign-in) are in Windows Credential Manager, or the Linux keyring on a Chromebook, never in these files. Nothing is sent anywhere except to the job sites you use, to Google Gemini with your own key for answers, and, if you connect Gmail, your summary emails through your own Gmail.

To try the app without touching your real data, set `NAUKRI_DATA_DIR` to another folder before starting it.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/divider-dark.svg">
    <img src="docs/readme/divider-light.svg" alt="" width="100%">
  </picture>
</p>

## <img src="docs/readme/step-7.svg" height="26" align="top"> Troubleshooting

| What you see | What to do |
| --- | --- |
| Windows says *"Windows protected your PC"* | Click **More info**, then **Run anyway**. The installer is not code-signed yet. |
| **Naukri session** shows signed out | Click the row and sign in again in the window that opens. Naukri ends sessions after a while. |
| Many jobs in **Action required** saying the Gemini limit was reached | Your free Gemini quota ran out for the day. The app waits out the shorter per-minute limit by itself. Apply to them with **Apply on Naukri**, or wait: they are tried again on the next run. |
| A job was skipped for "missing details" | Fill in salary, notice period or location in **Settings** so the app can answer honestly. |
| A job says **Not confirmed** | Naukri did not show its success message. Check the job on Naukri. It still counts towards your daily limit. |
| The window opens blank | When running from source, build the interface first (`npm --prefix ui run build`). |

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/divider-dark.svg">
    <img src="docs/readme/divider-light.svg" alt="" width="100%">
  </picture>
</p>

## <img src="docs/readme/step-8.svg" height="26" align="top"> Run it from source

You need Python 3.13 and [Node.js](https://nodejs.org) 22 or newer.

```powershell
# 1. Packages (versions are locked and checked by hash)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --require-hashes -r requirements.txt

# 2. The interface (again after any change in ui/)
npm --prefix ui ci
npm --prefix ui run build

# 3. Open the app
python gui_app.py
```

Prefer the command line? Sign in once with `python save_session.py`, then try a dry run. Use `--live` instead of `--dry-run` to send real applications:

```powershell
python main.py --dry-run --limit 2 --headed --skip-refresh
```

<details>
<summary><b>Tests</b></summary>

The tests use invented data and local mock pages, never the real Naukri. Google Chrome or Microsoft Edge must be installed. Build the interface first, or its tests are skipped.

```powershell
pip install --require-hashes -r requirements-dev.txt
python -m unittest discover -t . -s tests
```

GitHub also checks types, lint, test coverage, known vulnerabilities and leaked passwords on every pull request; see `.github/workflows/ci.yml`. Package versions are locked: to change one, edit `requirements.in` or `requirements-dev.in`, then run the command at the top of the matching `.txt` file.

</details>

<details>
<summary><b>Project structure</b></summary>

```text
├── gui_app.py               # Desktop window and the bridge the interface calls
├── main.py                  # Command line runner (--dry-run, --live, --limit, --headed, --skip-refresh)
├── save_session.py          # Sign in to Naukri once for the command line runner
├── config.py                # Settings, file locations and Gemini model options
├── ui/                      # Interface (React, TypeScript, Tailwind), built into one HTML file
├── core/
│   ├── browser.py           # Starts Chrome or Edge, the sign-in window and session checks
│   ├── runner.py            # One run: search, match, apply to the best first, record, summarise
│   ├── background.py        # One run without the window, for the daily schedule and main.py
│   ├── schedule.py          # Switches the daily run on and off in Windows or Linux
│   ├── ai.py                # Every Gemini request: pacing, waiting and limits
│   ├── job_scraper.py       # Naukri search pages and removing duplicate jobs
│   ├── resume_matcher.py    # Scores how well a job matches your resume
│   ├── applier.py           # Direct Apply and the questions drawer
│   ├── questionnaire.py     # Resume text and the Gemini question solver
│   ├── interview_prep.py    # AI interview preparation kits
│   ├── profile_refresher.py # Keeps your Naukri profile fresh
│   ├── tracker.py           # Application history, stages and the daily cap
│   ├── insights.py          # Dashboard and analytics figures
│   ├── job_export.py        # Status labels and CSV export
│   ├── settings_form.py     # Checks the settings form
│   ├── secret_store.py      # Windows Credential Manager or the Linux keyring
│   ├── file_access.py       # Retries reading and saving files another program has open
│   ├── stopping.py          # Lets Stop interrupt a run in the middle of a job
│   ├── notifier.py          # Run summaries (Gmail, Telegram)
│   ├── gmail.py             # Connect Gmail and send through it
│   ├── email_templates.py   # Fill the built email templates
│   ├── admins.py            # Who sees the admin page
│   └── updates.py           # App version and new release check
├── supabase/migrations/     # Database for the planned online accounts (not used by the app yet)
├── docs/                    # Project brief, the plan for online accounts, README pictures
├── scripts/                 # Installer build, icons, README pictures and screenshots
├── tests/                   # Automated tests with invented data and mock pages
├── build_exe.spec           # PyInstaller packaging
├── installer.iss            # Windows installer (Inno Setup 6)
└── scripts/build_deb.sh     # ChromeOS and Linux package
```

</details>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/divider-dark.svg">
    <img src="docs/readme/divider-light.svg" alt="" width="100%">
  </picture>
</p>

## <img src="docs/readme/step-9.svg" height="26" align="top"> Build and release

<details>
<summary><b>Build the Windows installer</b></summary>

1. Build the interface as above, then the app with PyInstaller:
   ```powershell
   .\.venv\Scripts\pyinstaller.exe build_exe.spec --noconfirm
   ```
2. Make the installer with Inno Setup 6:
   ```powershell
   & "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" installer.iss
   ```
   It is saved as `dist_installer\NaukriJobAssistant_Setup.exe`. `scripts/build_installer.ps1` does both steps.

</details>

<details>
<summary><b>Build the ChromeOS and Linux package</b></summary>

On Ubuntu 22.04 or Debian 12, after building the interface and installing `requirements-dev.txt`, run `bash scripts/build_deb.sh`. The package is saved in `dist_installer/`.

</details>

<details>
<summary><b>Release a new version</b></summary>

The app checks this repository's latest GitHub release when it opens and every six hours. People are told only when a release is newer than their version. Pushing code alone tells no one.

1. Change the number in `VERSION`, for example to `2.1.0`.
2. Describe what changed in `ui/src/whatsNew.ts`. People see this as a short tour after they update.
3. Merge that into `main`, then push a tag with the same number:
   ```bash
   git tag v2.1.0 && git push origin v2.1.0
   ```
   GitHub then tests the app, builds the Windows and ChromeOS installers, tries installing them, and publishes the release with the files the download buttons point to. If any step fails, nothing is published.

</details>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/readme/divider-dark.svg">
    <img src="docs/readme/divider-light.svg" alt="" width="100%">
  </picture>
</p>

## <img src="docs/readme/step-10.svg" height="26" align="top"> What's next: online accounts

The plan is to let many people use the app with their own account, while the automation keeps running on each person's PC. Accounts, settings and application history would be stored in Supabase (Postgres with sign-in), protected so each person can only see their own rows. Gemini keys and Naukri sessions stay on the PC.

The database is ready in `supabase/migrations/`. Sign-in and sync are not built yet. See [docs/SAAS_PLAN.md](docs/SAAS_PLAN.md) for the steps.

<br>

<p align="center">
  <img src="assets/logo.svg" width="40" alt=""><br>
  <sub>Built for job seekers in India · Not affiliated with Naukri.com or Info Edge</sub>
</p>
