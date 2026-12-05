# Naukri Auto-Apply — Complete Setup Guide for New Users

This automated bot runs locally on your Windows PC to:
1. **Refresh your profile headline** daily to boost recruiter search rankings.
2. **Search Naukri** for your target job titles and locations.
3. **Filter out external links** (only applies to internal Direct Apply listings).
4. **Answer screening questionnaires** automatically using your custom profile.
5. **Attach your resume** (`resume.pdf`) when requested.
6. **Run completely silently** in the background every morning via Windows Task Scheduler.

---

## Prerequisites (What You Need Before Starting)
- A **Windows 10 / 11** computer.
- **Python 3.10 or higher** installed (check by opening PowerShell and typing `python --version`).
  *(If not installed, download it from [python.org](https://www.python.org/downloads/) — make sure to check **"Add Python to PATH"** during installation).*
- **Google Chrome** or **Microsoft Edge** already installed on your PC.

---

## Step 1: Extract the Project Folder
1. Download and extract the zip file to any location on your PC, for example:
   - `C:\naukri_automation` or `D:\naukri_automation`
2. Open that folder.
3. Click in the folder path bar at the top, type **`powershell`**, and press **Enter**. A PowerShell terminal will open in that exact directory.

---

## Step 2: Add Your Resume
1. Copy your resume PDF into this project folder.
2. Rename the file to:
   ```text
   resume.pdf
   ```
*(Whenever a Naukri employer questionnaire asks to attach or upload a resume, the bot automatically uploads this file).*

---

## Step 3: Configure Your Job Search (`config.py`)

Open `config.py` in Notepad or VS Code and update these lines:

```python
# 1. Target Job Titles (Add the exact titles you want to search):
SEARCH_QUERIES: list[str] = [
    "Python Developer",
    "Django Developer",
    "Backend Developer",
    "FastAPI Developer",
]

# 2. Target Locations (Add your preferred cities, or "Remote"):
TARGET_LOCATIONS: list[str] = ["Hyderabad", "Bengaluru", "Remote"]

# 3. Your Experience Level (Sets the Naukri search filter):
EXPERIENCE_YEARS: int = 3

# 4. Job Freshness (Only search jobs posted within the last N days):
FRESHNESS_DAYS: int = 7

# 5. Daily Application Cap (Maximum applications per day, default 35):
DAILY_CAP: int = 35
```

---

## Step 4: Configure Your Answers & Skills (`profile_data.py`)

Open `profile_data.py`. This is where you tell the bot how to answer employer screening questions:

### 1. Map Your Skills to Experience Years (Near Line 20)
Update `SKILL_EXPERIENCE_YEARS` with your technical stack and years of experience:
```python
SKILL_EXPERIENCE_YEARS: dict[str, str] = {
    "python": "3",
    "django": "3",
    "fastapi": "2",
    "sql": "3",
    "postgresql": "3",
    "rest api": "3",
    "docker": "2",
    "aws": "2",
    "git": "3",
}
```
*(Whenever an employer asks "How many years of experience in Python?", the bot answers `3 Years`).*

### 2. Update Personal & Employment Details (Inside `QA_RULES`)
Look through the `QA_RULES` list and update the `answer` values to match your profile:

| Field to Update | Find Prompt In File | Example Value to Set |
| :--- | :--- | :--- |
| **Full Name** | `"full name"`, `"candidate name"` | `"Your Name"` |
| **Email** | `"email address"`, `"email id"` | `"your.email@gmail.com"` |
| **Phone** | `"phone number"`, `"mobile number"` | `"9876543210"` |
| **Current Employer** | `"current employer"`, `"current company"` | `"TCS"` / `"Infosys"` / `"Wipro"` |
| **Current Role** | `"current designation"`, `"current job title"` | `"Software Engineer"` |
| **Total Experience** | `"total work experience"`, `"total experience"` | `"3+ Years"` (numeric: `"3"`) |
| **Notice Period** | `"what is your official notice period"` | `"30 Days"` / `"60 Days"` / `"90 Days"` |
| **Notice Serving?** | `"are you currently serving your notice period"` | `"No"` (or `"Yes"`) |
| **Current CTC** | `"current annual ctc"` | `"6 LPA"` |
| **Expected CTC** | `"expected annual ctc"` | `"12-14 LPA"` |
| **Current City** | `"current location"`, `"current city"` | `"Hyderabad"` / `"Bengaluru"` / `"Pune"` |
| **Relocation** | `"willing to relocate"` | `"Yes"` / `"No"` |
| **Degree** | `"highest qualification"` | `"Bachelor's Degree"` / `"Master's Degree"` |
| **College** | `"college name"`, `"institute name"` | `"Your College Name"` |
| **Graduation Year**| `"graduation year"`, `"year of passing"` | `"2022"` |

---

## Step 5: Install Project Dependencies (One-Time)

In your PowerShell window, run:

```powershell
# 1. Create a virtual environment
python -m venv .venv

# 2. Install dependencies
.\.venv\Scripts\pip.exe install -r requirements.txt
```

> **Note:** You do **not** need to download or install Chromium. The bot automatically uses your installed Google Chrome or Microsoft Edge directly.

---

## Step 6: Log In Once to Naukri

Run:
```powershell
.\.venv\Scripts\python.exe save_session.py
```

1. Your Chrome/Edge browser will open on Naukri's login page.
2. Sign in manually with your **Email + Password, OTP, or Google**.
3. Once your Naukri homepage or profile loads, the script will detect your session, save your login profile locally to `data/browser_profile/`, and close automatically.
4. **You stay logged in permanently.** You will never need to enter your password again.

---

## Step 7: Test with a Safe Dry Run

Run:
```powershell
.\.venv\Scripts\python.exe main.py --dry-run --limit 3 --headed --verbose
```

- A browser window will open and search for your jobs.
- It filters out external links and verifies questionnaire forms.
- **Zero applications are submitted** in dry-run mode.
- Check the console output to make sure your answers and searches look correct.

---

## Step 8: Enable the Daily Background Service

Run:
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\register_task.ps1
```

**That's it! Everything is automated.**

### How It Works in the Background:
- Every morning at **10:00 AM**, Windows automatically runs the bot using `.venv\Scripts\pythonw.exe`.
- It runs **completely silently** in the background — no terminal window, no popup browser.
- It refreshes your profile headline timestamp to keep you at the top of recruiter searches.
- It applies up to **35 matching jobs per day** with human-like delays.
- It skips already-applied jobs and external company site redirects.
- If it reaches today's quota, it stops and rests until tomorrow.

---

## Useful Day-to-Day Commands

```powershell
# Run a small live test (applies to 3 jobs in a visible window):
.\.venv\Scripts\python.exe main.py --limit 3 --headed --force --verbose

# Trigger a background run right now manually:
schtasks /run /tn NaukriAutoApply

# View today's live activity log:
Get-Content .\logs\naukri_bot_$(Get-Date -Format yyyy-MM-dd).log -Wait

# Check task status in Windows Task Scheduler:
schtasks /query /tn NaukriAutoApply /fo LIST /v

# Temporarily pause the daily background service:
schtasks /change /tn NaukriAutoApply /disable

# Resume the daily background service:
schtasks /change /tn NaukriAutoApply /enable

# Delete the scheduled task completely:
schtasks /delete /tn NaukriAutoApply /f
```

---

## Frequently Asked Questions

### 1. What if my login session expires after a few months?
If Naukri logs you out, the bot safely aborts instead of failing. Simply run:
```powershell
.\.venv\Scripts\python.exe save_session.py
```
Log in again once, and the bot resumes automatically.

### 2. Can I change my job titles or locations later?
Yes! Simply open `config.py`, change `SEARCH_QUERIES` or `TARGET_LOCATIONS`, and save the file. The next scheduled run will automatically use your new search criteria.

### 3. How do I see which jobs were applied to?
All applied job IDs, titles, companies, timestamps, and application statuses are saved in:
- `data/applied_jobs.json`
- Daily log files under `logs/naukri_bot_YYYY-MM-DD.log`
