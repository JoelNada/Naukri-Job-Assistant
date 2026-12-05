"""Generate Google Docs styled guide (HTML and PDF) for sharing."""

from pathlib import Path
from playwright.sync_api import sync_playwright

BASE_DIR = Path(__file__).resolve().parent.parent
HTML_OUT = BASE_DIR / "SETUP_GUIDE_GOOGLE_DOC.html"
PDF_OUT = BASE_DIR / "SETUP_GUIDE_GOOGLE_DOC.pdf"

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Naukri Auto-Apply — Complete Setup Guide</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Google+Sans:wght@400;500;700&family=Roboto:ital,wght@0,400;0,500;0,700;1,400&family=Roboto+Mono:wght@400;500&display=swap');

  @page {
    size: A4;
    margin: 20mm 18mm 20mm 18mm;
  }

  body {
    background-color: #f8f9fa;
    font-family: 'Roboto', -apple-system, BlinkMacSystemFont, 'Segoe UI', Arial, sans-serif;
    color: #202124;
    margin: 0;
    padding: 24px;
    line-height: 1.6;
  }

  .doc-container {
    max-width: 820px;
    margin: 0 auto;
    background: #ffffff;
    padding: 48px 56px;
    box-shadow: 0 1px 3px rgba(60,64,67, 0.15), 0 1px 2px rgba(60,64,67, 0.3);
    border-radius: 8px;
  }

  .doc-header-badge {
    display: inline-block;
    background: #e8f0fe;
    color: #1a73e8;
    font-weight: 500;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.8px;
    padding: 4px 10px;
    border-radius: 12px;
    margin-bottom: 12px;
  }

  h1 {
    font-family: 'Google Sans', 'Roboto', sans-serif;
    font-size: 26pt;
    font-weight: 700;
    color: #202124;
    line-height: 1.25;
    margin: 0 0 8px 0;
  }

  .subtitle {
    font-size: 12pt;
    color: #5f6368;
    margin-bottom: 24px;
    padding-bottom: 16px;
    border-bottom: 1px solid #dadce0;
  }

  h2 {
    font-family: 'Google Sans', 'Roboto', sans-serif;
    font-size: 15pt;
    font-weight: 700;
    color: #1a73e8;
    margin-top: 32px;
    margin-bottom: 12px;
    padding-bottom: 4px;
    border-bottom: 1.5px solid #e8f0fe;
    display: flex;
    align-items: center;
  }

  h3 {
    font-family: 'Google Sans', 'Roboto', sans-serif;
    font-size: 12pt;
    font-weight: 600;
    color: #202124;
    margin-top: 20px;
    margin-bottom: 8px;
  }

  p {
    margin: 0 0 12px 0;
    font-size: 10.5pt;
    color: #3c4043;
  }

  ul, ol {
    margin: 0 0 16px 0;
    padding-left: 24px;
  }

  li {
    margin-bottom: 6px;
    font-size: 10.5pt;
    color: #3c4043;
  }

  .callout-box {
    background: #f1f3f4;
    border-left: 4px solid #1a73e8;
    padding: 12px 16px;
    border-radius: 0 6px 6px 0;
    margin: 16px 0;
    font-size: 10pt;
    color: #3c4043;
  }

  .callout-box.tip {
    background: #e6f4ea;
    border-left-color: #137333;
    color: #137333;
  }

  .callout-box.warning {
    background: #fef7e0;
    border-left-color: #f9ab00;
    color: #7a5200;
  }

  pre {
    background: #202124;
    color: #e8eaed;
    font-family: 'Roboto Mono', Consolas, monospace;
    font-size: 9.5pt;
    padding: 14px 16px;
    border-radius: 6px;
    overflow-x: auto;
    margin: 12px 0 16px 0;
    line-height: 1.45;
  }

  code {
    font-family: 'Roboto Mono', Consolas, monospace;
    font-size: 9.5pt;
    background: #f1f3f4;
    color: #c5221f;
    padding: 2px 5px;
    border-radius: 4px;
  }

  pre code {
    background: transparent;
    color: inherit;
    padding: 0;
  }

  table {
    width: 100%;
    border-collapse: collapse;
    margin: 16px 0;
    font-size: 10pt;
  }

  th {
    background: #f8f9fa;
    color: #202124;
    font-weight: 600;
    text-align: left;
    padding: 10px 12px;
    border: 1px solid #dadce0;
  }

  td {
    padding: 9px 12px;
    border: 1px solid #dadce0;
    color: #3c4043;
  }

  tr:nth-child(even) td {
    background: #fafafa;
  }

  .step-num {
    background: #1a73e8;
    color: white;
    width: 24px;
    height: 24px;
    border-radius: 50%;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 11pt;
    font-weight: 600;
    margin-right: 10px;
  }

  @media print {
    body {
      background: white;
      padding: 0;
    }
    .doc-container {
      box-shadow: none;
      padding: 0;
      max-width: 100%;
    }
  }
</style>
</head>
<body>

<div class="doc-container">

  <div class="doc-header-badge">Google Docs Edition &bull; Quickstart Guide</div>
  <h1>Naukri Auto-Apply Local Service</h1>
  <div class="subtitle">Complete Step-by-Step Setup Guide &bull; Automated Daily Applications & Profile Ranking</div>

  <div class="callout-box">
    <b>What this tool does for you:</b>
    <br>&bull; <b>Refreshes your profile headline every day</b> so recruiters see your profile at the top of fresh active candidates.
    <br>&bull; <b>Searches Naukri</b> for your exact desired roles, experience level, and preferred cities.
    <br>&bull; <b>Filters out external company links</b> — only applies to internal direct applications.
    <br>&bull; <b>Answers screening questions</b> (CTC, notice period, tech skills) automatically and attaches your resume.
    <br>&bull; <b>Runs 100% silently in the background</b> every day via Windows Task Scheduler.
  </div>

  <h2>Prerequisites</h2>
  <ul>
    <li><b>Windows 10 / 11</b> PC.</li>
    <li><b>Google Chrome</b> or <b>Microsoft Edge</b> installed.</li>
    <li><b>Python 3.10+</b> installed (<a href="https://www.python.org/downloads/">python.org</a> — check <i>"Add Python to PATH"</i> during install).</li>
  </ul>

  <h2><span class="step-num">1</span> Unzip the Project</h2>
  <p>Extract the zip archive into any directory, for example: <code>C:\naukri_automation</code> or <code>D:\naukri_automation</code>.</p>
  <p>Open that folder, click on the address bar at the top, type <code>powershell</code>, and press <b>Enter</b>.</p>

  <h2><span class="step-num">2</span> Place Your Resume</h2>
  <p>Copy your resume PDF into this folder and rename it exactly to:</p>
  <pre><code>resume.pdf</code></pre>
  <p><i>The bot will automatically attach this file whenever an employer questionnaire requests a resume or CV.</i></p>

  <h2><span class="step-num">3</span> Configure Your Job Search (config.py)</h2>
  <p>Open <code>config.py</code> in Notepad or VS Code and customize your target job titles and locations:</p>

  <pre><code># 1. Exact job titles to search on Naukri:
SEARCH_QUERIES = [
    "Python Developer",
    "Django Developer",
    "Backend Developer",
    "Data Engineer",
]

# 2. Preferred job cities (or "Remote"):
TARGET_LOCATIONS = ["Hyderabad", "Bengaluru", "Remote"]

# 3. Your experience level (in years):
EXPERIENCE_YEARS = 3

# 4. Only search jobs posted in the last N days:
FRESHNESS_DAYS = 7

# 5. Maximum applications submitted per day:
DAILY_CAP = 35</code></pre>

  <h2><span class="step-num">4</span> Configure Your Experience & Answers (profile_data.py)</h2>
  <p>Open <code>profile_data.py</code> to configure how the bot answers employer screening questions:</p>

  <h3>1. Technical Skill Years (Near Line 20)</h3>
  <pre><code>SKILL_EXPERIENCE_YEARS = {
    "python": "3",
    "django": "3",
    "fastapi": "2",
    "sql": "3",
    "postgresql": "3",
    "aws": "2",
    "docker": "2",
    "git": "3",
}</code></pre>

  <h3>2. Personal & Employment Information</h3>
  <table>
    <thead>
      <tr>
        <th>Question / Field</th>
        <th>Example Value to Put</th>
        <th>Notes</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td><b>Full Name</b></td>
        <td><code>Your Full Name</code></td>
        <td>Candidate name in form inputs</td>
      </tr>
      <tr>
        <td><b>Email & Phone</b></td>
        <td><code>you@email.com</code> / <code>9876543210</code></td>
        <td>Your primary contact info</td>
      </tr>
      <tr>
        <td><b>Current Employer</b></td>
        <td><code>Cognizant</code> / <code>TCS</code> / <code>Infosys</code></td>
        <td>Current company name</td>
      </tr>
      <tr>
        <td><b>Current Role</b></td>
        <td><code>Software Engineer</code></td>
        <td>Your current designation</td>
      </tr>
      <tr>
        <td><b>Total Work Experience</b></td>
        <td><code>3+ Years</code> (numeric: <code>3</code>)</td>
        <td>Overall industry experience</td>
      </tr>
      <tr>
        <td><b>Official Notice Period</b></td>
        <td><code>30 Days</code> / <code>60 Days</code> / <code>90 Days</code></td>
        <td>Your contractual notice</td>
      </tr>
      <tr>
        <td><b>Notice Serving?</b></td>
        <td><code>No</code> (or <code>Yes</code>)</td>
        <td>Current serving status</td>
      </tr>
      <tr>
        <td><b>Current CTC</b></td>
        <td><code>6 LPA</code> (numeric: <code>6</code>)</td>
        <td>Current compensation</td>
      </tr>
      <tr>
        <td><b>Expected CTC</b></td>
        <td><code>12-14 LPA</code> (numeric: <code>13</code>)</td>
        <td>Expected compensation</td>
      </tr>
      <tr>
        <td><b>Current Location</b></td>
        <td><code>Hyderabad</code> / <code>Bengaluru</code></td>
        <td>Your resident city</td>
      </tr>
      <tr>
        <td><b>Willing to Relocate?</b></td>
        <td><code>Yes</code> (or <code>No</code>)</td>
        <td>Relocation preference</td>
      </tr>
      <tr>
        <td><b>Highest Degree</b></td>
        <td><code>Bachelor's Degree</code></td>
        <td>Full-time qualification</td>
      </tr>
      <tr>
        <td><b>College Name</b></td>
        <td><code>Your University / Institute Name</code></td>
        <td>Graduating institution</td>
      </tr>
      <tr>
        <td><b>Year of Passing</b></td>
        <td><code>2022</code></td>
        <td>Graduation year</td>
      </tr>
    </tbody>
  </table>

  <h2><span class="step-num">5</span> Install Dependencies (One-Time)</h2>
  <p>In your PowerShell terminal, run these 2 quick commands:</p>

  <pre><code># 1. Create isolated Python environment
python -m venv .venv

# 2. Install required packages
.\.venv\Scripts\pip.exe install -r requirements.txt</code></pre>

  <div class="callout-box tip">
    <b>No Chromium Download Needed:</b> The bot uses your installed Google Chrome or Microsoft Edge directly. No 200MB+ download required!
  </div>

  <h2><span class="step-num">6</span> Log In Once to Naukri</h2>
  <p>Run the login script in PowerShell:</p>
  <pre><code>.\.venv\Scripts\python.exe save_session.py</code></pre>

  <ol>
    <li>Your Chrome / Edge browser will open on Naukri's sign-in page.</li>
    <li>Log in with your <b>Email + Password / OTP / Google</b>.</li>
    <li>Once your profile page loads, the terminal will confirm: <i>"Login detected and saved!"</i> and close the browser automatically.</li>
  </ol>
  <p><b>Your session is now saved permanently on your computer. You will never be asked for passwords again.</b></p>

  <h2><span class="step-num">7</span> Test with a Safe Dry Run</h2>
  <p>Before submitting real applications, run a dry run to verify everything:</p>
  <pre><code>.\.venv\Scripts\python.exe main.py --dry-run --limit 3 --headed --verbose</code></pre>
  <p>The browser will search your jobs, filter external links, and test the questionnaires. <b>Zero applications are submitted in dry run mode.</b></p>

  <h2><span class="step-num">8</span> Enable the Daily Silent Background Service</h2>
  <p>To let the bot apply for you automatically every single morning without lifting a finger:</p>
  <pre><code>powershell -ExecutionPolicy Bypass -File .\scripts\register_task.ps1</code></pre>

  <div class="callout-box tip">
    <b>You are all set!</b>
    <br>&bull; Every day at <b>10:00 AM</b>, Windows runs the bot silently in the background.
    <br>&bull; No command window flashes on your screen.
    <br>&bull; It applies up to <b>35 matching jobs per day</b> with human-like delays.
    <br>&bull; It tracks all applied jobs in <code>data/applied_jobs.json</code> so you never re-apply to the same position twice.
  </div>

  <h2>Useful Daily Commands</h2>
  <pre><code># Test a small supervised live run (applies to 3 real jobs in a visible window):
.\.venv\Scripts\python.exe main.py --limit 3 --headed --force --verbose

# Run a silent background batch right now:
schtasks /run /tn NaukriAutoApply

# View today's live activity log:
Get-Content .\logs\naukri_bot_$(Get-Date -Format yyyy-MM-dd).log -Wait

# Pause the daily service temporarily:
schtasks /change /tn NaukriAutoApply /disable

# Resume the daily service:
schtasks /change /tn NaukriAutoApply /enable</code></pre>

</div>

</body>
</html>
"""

def main():
    HTML_OUT.write_text(HTML_TEMPLATE, encoding="utf-8")
    print(f"Wrote Google Doc styled HTML to: {HTML_OUT}")

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.set_content(HTML_TEMPLATE)
        page.pdf(
            path=str(PDF_OUT),
            format="A4",
            print_background=True,
            margin={"top": "15mm", "bottom": "15mm", "left": "15mm", "right": "15mm"},
        )
        browser.close()
        print(f"Generated Google Doc styled PDF at: {PDF_OUT}")

if __name__ == "__main__":
    main()
