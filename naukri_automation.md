# Naukri Auto-Apply Local Background Service — Complete Architecture & Build Blueprint

> **How to use this document in a new workspace:**
> Copy this file into your new project workspace (for example, as `PROJECT_SPEC.md`) and tell the AI assistant:
> *"Read `PROJECT_SPEC.md` and execute the build action plan."*

---

## 1. System Architecture Overview

```
+-------------------------------------------------------------------+
|               Windows Task Scheduler (Background)                 |
|  Triggers: Daily schedule AND/OR On Workstation Unlock / Log On   |
|  Runner:   .venv\Scripts\pythonw.exe main.py (silent, no console) |
+---------------------------------+---------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
|                     main.py (Orchestrator)                        |
|  1. Load config (.env + config.py) & persistent browser profile    |
|  2. Verify session validity (abort + alert if login expired)      |
|  3. Run Profile Refresher (update headline/summary timestamp)     |
|  4. Iterate search queries -> collect matching Naukri job cards   |
|  5. Filter out already-applied IDs (data/applied_jobs.json)       |
|  6. Filter out external links ("Apply on Company Site")           |
|  7. Apply up to DAILY_CAP (default: 35) with random jitter delays  |
|  8. Save logs + send optional summary notification                |
+--------+-------------------------+-----------------------+--------+
         |                         |                       |
         v                         v                       v
+-----------------+    +-----------------------+    +---------------+
| job_scraper.py  |    | questionnaire_solver  |    | notifier.py   |
| - Search URLs   |    | 1. Exact/Fuzzy match  |    | - File logs   |
| - Pagination    |    |    against Section 6  |    | - Optional    |
| - Direct Apply  |    | 2. Fallback: Gemini   |    |   Email /     |
|   detection     |    |    Flash API (.env)   |    |   Telegram    |
+-----------------+    +-----------------------+    +---------------+
```

---

## 2. Target Project Directory Layout

```text
naukri-auto-apply/
├── .env.example              # Template for optional GEMINI_API_KEY, email/Telegram tokens
├── .gitignore                # Ignore .venv/, .env, data/session.json, logs/
├── requirements.txt          # playwright, playwright-stealth, python-dotenv, google-genai, rapidfuzz
├── README.md                 # Quickstart & troubleshooting guide
├── config.py                 # Search keywords, locations, experience filter, daily cap, delays, dry-run flag
├── profile_data.py           # Structured candidate answers & descriptive responses (Section 6)
├── save_session.py           # ONE-TIME interactive script: opens browser for manual login & persists profile
├── main.py                   # Headless entry point orchestrating refresh + search + apply + summary
├── core/
│   ├── __init__.py
│   ├── browser.py            # Playwright persistent context launcher (Chrome/Chromium, stealth flags)
│   ├── profile_refresher.py  # Touches/re-saves Naukri resume headline or profile summary to boost rank
│   ├── job_scraper.py        # Searches Naukri, paginates results, extracts job metadata, checks Direct Apply
│   ├── applier.py            # Clicks Apply, detects instant-apply vs. questionnaire drawer/modal, submits
│   ├── questionnaire.py      # Parses DOM questions (radio, checkbox, dropdown, text) & resolves answers
│   ├── tracker.py            # Persistent JSON/SQLite store of applied/skipped/failed job IDs & daily counts
│   └── notifier.py           # Structured rotating logs + optional daily summary notification
├── scripts/
│   └── register_task.ps1     # Registers Windows Task Scheduler job using pythonw.exe (silent background)
├── data/                     # Runtime state (gitignored)
│   ├── browser_profile/      # Persistent Chromium/Chrome user data dir (cookies, localStorage, IndexedDB)
│   ├── session.json          # Optional exported storageState snapshot
│   └── applied_jobs.json     # History of job IDs, timestamps, statuses, and skip reasons
└── logs/                     # Daily execution logs (gitignored)
```

---

## 3. Core Engineering Safeguards (Why It Won't Fail)

1. **Local Execution (Residential IP):** Runs directly on the user's Windows PC, avoiding Oracle/AWS/GCP datacenter IP bans from Cloudflare/Akamai.
2. **Zero-OTP Persistent Browser Profile:** `save_session.py` (or `main.py --login` on first run) opens a visible Chrome/Chromium window once using Playwright's `launch_persistent_context` (`data/browser_profile/`) so the user handles email/password + SMS OTP + CAPTCHA manually. Because cookies, `localStorage`, `IndexedDB`, and device trust tokens are persisted in `data/browser_profile/`, every subsequent headless run stays logged in automatically. If a run ever detects a redirect to `/nlogin/login`, it cleanly aborts and logs/notifies *"Session expired — re-run save_session.py"* rather than failing silently or looping.
3. **Strict Direct-Apply Filtering:**
   - Before clicking, inspect the job detail button/label.
   - If button reads **"Apply on company site"** (or opens an external domain redirect), immediately record as `skipped_external` and move on.
   - Only process internal Naukri applications (instant apply or Naukri intermediate questionnaire drawer).
4. **Two-Stage Questionnaire Solver (`core/questionnaire.py`):**
   - **Stage 1 (Deterministic + Fuzzy Match):** Normalize the scraped question prompt and match against `profile_data.py` using keyword rules and `rapidfuzz` similarity matching. Handles radio buttons, `<select>` dropdowns, numeric inputs, and textareas.
   - **Stage 2 (Optional LLM Fallback):** If confidence is below threshold and `GEMINI_API_KEY` is configured in `.env`, send the question text, input type, available options, and full candidate profile summary to Gemini Flash to pick/format the exact answer.
   - **Stage 3 (Safe Skip Guard):** If a mandatory question still cannot be answered confidently (no API key and no rule match), cancel/close that application cleanly and log it as `skipped_unknown_question` instead of submitting garbage data.
5. **Anti-Ban Telemetry & Rate Limits:**
   - Daily hard cap: default **35 applications/day** (configurable in `config.py`).
   - Random human-like delays: **15–30 seconds** between applications, **2–5 seconds** between scrolling/clicking fields.
   - Deduplication: Never re-apply to a job ID already recorded in `data/applied_jobs.json`.
   - **Dry-Run Mode (`DRY_RUN=True`):** Tests login, search, filtering, and questionnaire filling *without* clicking final submit until the user validates everything.

---

## 4. Background Windows Scheduling Design

- **Runner:** `.venv\Scripts\pythonw.exe` (no terminal window flashes on screen while working).
- **Triggers (`scripts/register_task.ps1`):**
  - Daily schedule (e.g., 10:00 AM) **plus** "At Log On / Workstation Unlock" with a built-in guard in `tracker.py` so the bot **runs at most once per calendar day** (if it already hit today's run or daily cap, it exits immediately in <1 second).
  - Configured with *"Start the task only if the computer is on AC power"* disabled or optional, and *"Wake the computer"* optional depending on user preference.
- **Lid-Closed Option:** Document instructions for `powercfg.cpl` ("When I close the lid -> Plugged in -> Do nothing") if the user wants unattended runs while plugged in with the lid shut; otherwise, the "At Unlock" trigger handles runs automatically whenever the laptop is used.

---

## 5. Step-by-Step Build & Verification Action Plan

When executing in the new workspace, follow this exact sequence:

1. **Step 1 — Initialize Workspace & Environment**
   - Verify Python 3.15+ (`python --version`) in the active workspace root.
   - Create `.venv`, activate it, and install packages from `requirements.txt` (`playwright`, `playwright-stealth`, `python-dotenv`, `rapidfuzz`, `google-genai`).
   - Install Chromium browser binary via `playwright install chromium`.
2. **Step 2 — Configuration & Candidate Knowledge Base**
   - Create `.env.example`, `.gitignore`, `config.py`, and `profile_data.py` populated with all answers from Section 6.
3. **Step 3 — Browser & Session Management**
   - Implement `core/browser.py` and `save_session.py` using a persistent browser profile (`data/browser_profile/`, preferring installed Chrome via `channel="chrome"` with Chromium fallback).
   - Prompt the user to run `python save_session.py`, log in to Naukri once manually, and verify `data/browser_profile/` (and optional `data/session.json` snapshot) is persisted.
4. **Step 4 — Profile Refresher & Job Scraper**
   - Implement `core/profile_refresher.py` and `core/job_scraper.py`.
   - Test against live Naukri using the saved session (read-only) to confirm DOM selectors for job cards, pagination, and "Apply on company site" detection match current Naukri markup.
5. **Step 5 — Applier, Questionnaire Solver & Tracker**
   - Implement `core/tracker.py`, `core/questionnaire.py`, and `core/applier.py`.
   - Run unit tests on `questionnaire.py` against sample questions from all 9 categories to verify fuzzy matching and radio/dropdown selection logic.
6. **Step 6 — End-to-End Dry Run & Live Validation**
   - Implement `main.py` and `core/notifier.py`.
   - Run `python main.py --dry-run` (limit 3 jobs) to inspect logs, verify questionnaire answers, and confirm zero crashes without submitting.
   - Flip to live mode (`--limit 5`) for supervised initial verification, then enable full daily cap (`35`).
7. **Step 7 — Background Service Registration**
   - Create and run `scripts/register_task.ps1` (and document how to pause/disable/check logs).

---

## 6. Candidate Profile & Questionnaire Knowledge Base

### 1. Notice Period & Joining
| Question | Answer |
| :--- | :--- |
| What is your official notice period? | 90 Days |
| Are you currently serving your notice period? | No |
| What is your exact Last Working Day (LWD)? | Not Applicable |
| Is your notice period negotiable? | Yes |
| If negotiable, what is the earliest you can join? | 30 Days |
| Does your current organization have a notice period buyout option? | Yes |
| Are you currently working or unemployed? | Working |

### 2. Compensation (CTC) & Offers
| Question | Answer |
| :--- | :--- |
| Current Annual CTC | 5 LPA |
| Fixed Component | 4.6 LPA |
| Variable / Bonus Component | 0.5 LPA |
| Expected Annual CTC | 12-15 LPA |
| Is expected CTC negotiable? | Yes |
| Holding any offers? | No |
| Offered CTC (if any) | N/A |
| Joining date for another offer | N/A |

### 3. Experience & Employment History
| Question | Answer |
| :--- | :--- |
| Total Work Experience | 4+ Years |
| Relevant Experience | 4 Years |
| Current Designation | Programmer Analyst |
| Current Employer | Cognizant |
| Payroll Type | Permanent Payroll |
| Career Gaps | No |
| Gap Reason | N/A |
| Reason for Job Change | Better Career Growth |

### 4. Location, Relocation & Work Mode
| Question | Answer |
| :--- | :--- |
| Current Location | Hyderabad |
| Are you currently in the job location city? | Yes |
| Willing to Relocate? | Yes |
| Comfortable with 5 Days WFO? | Yes |
| Comfortable with Hybrid? | Yes |
| Comfortable with Rotational / Night Shifts? | No |
| Willing to Work Weekends? | No |
| Open to Domestic/International Travel? | Yes |
| Own Vehicle / Reliable Commute? | Yes |

### 5. Education & Certifications
| Question | Answer |
| :--- | :--- |
| Highest Qualification | Bachelor's Degree |
| Degree Type | Full-Time |
| Graduation Year | 2022 |
| 60%+ Throughout Academics? | Yes |
| Active Backlogs? | No |
| Mandatory Certifications Mentioned in JD? | No |

### 6. Technical / Role-Specific Screening
| Question | Answer |
| :--- | :--- |
| Experience in Required Skill | 4 Years |
| Skill Rating (1-5) | 4 |
| End-to-End Implementation Experience | Yes |
| Largest Team Managed | N/A |
| Sales Target Achievement | N/A |
| Tools Used | Salesforce, Tomo |
| Core Responsibilities | Coding user stories, developing enhancements, reviewing peer code, fixing defects |

### 7. Compliance & Background Verification
| Question | Answer |
| :--- | :--- |
| Worked with Hiring Company Previously? | No |
| Previous Employee ID | N/A |
| Interviewed with Hiring Company Recently? | No |
| Relatives Working in Hiring Company? | No |
| Valid Indian Passport? | Yes |
| Valid US/UK/Schengen Visa? | No |
| Have Mandatory Documents? | Yes |
| Indian Citizen? | Yes |
| Available for Walk-in Interview? | Yes |

### 8. Skill-Specific Answers
| Question | Answer |
| :--- | :--- |
| React Experience | 4 Years |
| JavaScript Experience | 4 Years |
| Java Experience | 4 Years |
| Spring Boot Experience | 4 Years |
| REST API Experience | 4 Years |
| Redux Experience | 4 Years |
| Material UI Experience | 4 Years |
| Tailwind CSS Experience | 4 Years |
| Git Experience | 4 Years |

### 9. Common Descriptive Answers
* **Tell us about yourself:**
  > I am a Programmer Analyst at Cognizant with 4+ years of experience in frontend and full-stack web application development. My primary skills include React.js, JavaScript, Java, Spring Boot, REST APIs, Redux, Material UI, and Tailwind CSS. I have worked on enterprise applications for large-scale clients and have experience in development, code reviews, defect fixes, and feature enhancements.
* **Why are you looking for a change?**
  > I am looking for opportunities that provide better career growth, challenging projects, stronger technical exposure, and opportunities to work on modern technologies such as React, Java, Spring Boot, and Full Stack development.
* **Current Responsibilities:**
  > Developing new features, enhancing existing functionality, fixing defects, participating in code reviews, collaborating with stakeholders, and maintaining enterprise web applications.
* **Why should we hire you?**
  > I bring strong experience in React.js, JavaScript, Java, Spring Boot, and enterprise application development. I have worked in agile teams, delivered business-critical features, participated in code reviews, and consistently focused on quality and user experience.

---

## 7. Open Inputs to Confirm at Build Start
1. **Target Search Queries & Locations:** Exact job search titles (e.g., `"React Developer"`, `"Java Full Stack Developer"`, `"Spring Boot Developer"`) and target cities (`Hyderabad` only, or `Hyderabad`, `Bangalore`, `Pune`, `Remote`).
2. **Notifications:** Whether to use local log files only, or also configure email/Telegram summaries.
3. **LLM Fallback:** Whether to provide a free `GEMINI_API_KEY` in `.env` for unknown screening questions.
