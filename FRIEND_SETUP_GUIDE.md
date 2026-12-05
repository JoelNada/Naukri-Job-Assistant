# Quickstart Guide for Friends (5-Minute Setup)

Welcome! This is an automated local background bot that refreshes your Naukri profile daily and applies to matching Direct Apply jobs on your behalf.

---

## What You Need
- A Windows computer with **Python 3.10+** and **Google Chrome** installed.

---

## Step 1 — Unzip & Open PowerShell
1. Extract the zip file into any folder (for example: `C:\naukri-bot` or `D:\naukri_automation`).
2. Open **PowerShell** in that folder (you can click the folder address bar, type `powershell`, and press Enter).

---

## Step 2 — Install Dependencies (One-Time)
Copy and run these commands in PowerShell:

```powershell
# Create virtual environment
python -m venv .venv

# Install requirements
.\.venv\Scripts\pip.exe install -r requirements.txt
```
*(No browser download needed — the bot uses your installed Google Chrome or Microsoft Edge automatically).*

---

## Step 3 — Put Your Resume in the Folder
Copy your resume PDF into this folder and name it:
```text
resume.pdf
```
*(The bot automatically attaches this PDF whenever an employer asks to upload a resume).*

---

## Step 4 — Customize Your Details

### 1. `config.py`
Open `config.py` in Notepad or VS Code and adjust:
- `SEARCH_QUERIES`: Your target job titles (e.g. `["React Developer", "Python Developer", "Full Stack Developer"]`).
- `TARGET_LOCATIONS`: Your target city (e.g. `["Hyderabad"]` or `["Bangalore"]` or `["Pune"]`).
- `EXPERIENCE_YEARS`: Your years of experience (e.g. `4`).

### 2. `profile_data.py`
Open `profile_data.py` and replace the candidate details with your own:
- Full Name, Email, Phone Number, Current Company.
- Total experience, current CTC, expected CTC, notice period.
- Skill experience years in `SKILL_EXPERIENCE_YEARS`.

---

## Step 5 — Log In Once to Naukri

Run this command in PowerShell:
```powershell
.\.venv\Scripts\python.exe save_session.py
```

- Your Chrome browser will open on Naukri's login page.
- Log in manually with your Email + Password / OTP / Google.
- Once you see your Naukri profile/homepage, the script will say **"Login detected and saved!"** and close automatically.
- Your session is now saved locally on your computer—you will not need to enter passwords again.

---

## Step 6 — Test with a Safe Dry Run

Run a dry run to make sure it searches your jobs and fills forms correctly **without submitting**:

```powershell
.\.venv\Scripts\python.exe main.py --dry-run --limit 3 --headed --verbose
```

Watch the browser search and verify the forms. Zero applications are submitted in dry run mode.

---

## Step 7 — Enable the Background Service

Once you're satisfied with the dry run, turn on the silent background service:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\register_task.ps1
```

**Done!**
- Every day at **10:00 AM**, Windows automatically runs the bot in the background (no popup window).
- It refreshes your profile headline to keep your recruiter rank high.
- It applies up to **35 matching jobs per day** with human delays.
- You can check what it did anytime by viewing the logs in `logs/`.

---

### Useful Commands

```powershell
# Run a small live test (applies to 3 real jobs in a visible window):
.\.venv\Scripts\python.exe main.py --limit 3 --headed --force --verbose

# Run a silent background run right now:
schtasks /run /tn NaukriAutoApply

# Watch today's log live:
Get-Content .\logs\naukri_bot_$(Get-Date -Format yyyy-MM-dd).log -Wait

# Stop / pause the service:
schtasks /change /tn NaukriAutoApply /disable

# Re-enable:
schtasks /change /tn NaukriAutoApply /enable
```
