"""Makes the README screenshots: fills a scratch folder with invented jobs and photographs each page.

Never run this on your real data. It refuses to start unless NAUKRI_DATA_DIR names a scratch folder:

    $env:NAUKRI_DATA_DIR = "$env:TEMP\naukri-readme-demo"; python scripts/make_readme_screenshots.py

Build the interface first (npm --prefix ui run build). Pictures go to docs/readme/screenshots/.
"""

import os
import random
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

if not os.environ.get("NAUKRI_DATA_DIR"):
    sys.exit("Set NAUKRI_DATA_DIR to an empty scratch folder first, so your real job history is never touched.")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
import config  # noqa: E402
RESUME = str(Path(tempfile.gettempdir()) / "Demo_User_Resume.pdf")
Path(RESUME).touch()
config.ensure_runtime_dirs()
for p in (config.APPLIED_JOBS_FILE, config.USER_CONFIG_FILE):
    p.unlink(missing_ok=True)
from core.updates import APP_VERSION  # noqa: E402
cfg = {**config.get_default_user_config(), "last_seen_version": APP_VERSION, "dry_run": True, "daily_cap": 35,
       "search_queries": ["Python Developer", "Backend Engineer", "Full Stack Developer", "SDE 1"],
       "resume_path": RESUME, "target_locations": ["Hyderabad", "Bengaluru", "Remote"], "experience_years": 1,
       "candidate_profile": {"full_name": "Demo User", "current_ctc": "4.5 LPA", "expected_ctc": "8 LPA", "notice_period": "30 days", "city": "Hyderabad"}}
config.save_user_config(cfg)
config.GEMINI_API_KEY = "demo"  # pragma: allowlist secret
from core.tracker import JobTracker  # noqa: E402
random.seed(7)
t = JobTracker()
companies = ["Zentrix Labs","Brightwave Tech","Northpeak Systems","Kaveri Software","Orbitly","Finlane","Cloudmint","Medisync Health","Tarang Analytics","Quillstack","Rupeeflow","Lumen Retail","Sahyadri Data","Nimbus Works","Pixelforge","Tensora AI","Kitekite","Greenloop","Vistara Digital","Arcadia Infotech"]
titles = ["Python Developer","Backend Engineer","Full Stack Developer","SDE 1","React Developer","Software Engineer","Associate Software Engineer","Data Engineer","FastAPI Developer","Node.js Developer"]
now = datetime.now()
ids=[]
for i in range(64):
    jid=str(100000+i)
    r=random.random()
    st = "applied" if r<0.62 else "skipped_low_match" if r<0.75 else "skipped_external" if r<0.83 else "ai_limit" if r<0.92 else "skipped_unknown_question"
    m=random.randint(58,94) if st!="skipped_low_match" else random.randint(30,49)
    t.record_job(job_id=jid,title=random.choice(titles),company=random.choice(companies),url=f"https://www.naukri.com/job-listings-{jid}",query=random.choice(["Python Developer","Backend Engineer","Full Stack Developer","SDE 1"]),status=st,reason=f"{m}% match" if st!="ai_limit" else f"{m}% match · Gemini limit reached")
    ts=(now-timedelta(days=random.choice([0,0,1,1,2,2,3,3,4,5,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29]),hours=random.randint(0,8))).isoformat(timespec="seconds")
    t.data["jobs"][jid]["timestamp"]=ts
    ids.append((jid,st))
applied=[j for j,s in ids if s=="applied"]
t.save()
for j in applied[:6]: t.set_stage(j,"under_review")
for k,j in enumerate(applied[6:9]): t.set_stage(j,"interview",(now+timedelta(days=k+1)).replace(hour=11+k,minute=0).isoformat(timespec="minutes"))
t.set_stage(applied[9],"offer")
for j in applied[10:15]: t.set_stage(j,"rejected")
t.set_prep(applied[6],{"summary":"A backend role on a Python and FastAPI team building payment APIs. Expect questions on API design, SQL and testing.",
 "questions":[{"question":"Walk me through an API you designed end to end.","why":"The role owns public payment APIs.","points":["Resource naming and versioning","Validation and error shapes","How you tested it"]},
              {"question":"How would you find a slow SQL query in production?","why":"The description mentions Postgres performance.","points":["EXPLAIN ANALYZE","Indexes and N+1 queries","Measure before and after"]},
              {"question":"How do you make a retryable job safe to run twice?","why":"Payments must never be sent twice.","points":["Idempotency keys","Write before the side effect"]}],
 "revise":["FastAPI dependency injection","Postgres indexes","pytest fixtures"],"ask":["How is on-call shared?","What does the first 90 days look like?"],"from_description":True})
for d in range(9,0,-1):
    st=(now-timedelta(days=d,hours=-9)).isoformat(timespec="seconds")
    t.add_run({"started_at":st,"finished_at":(now-timedelta(days=d,hours=-9,minutes=-22)).isoformat(timespec="seconds"),"dry_run":d%4==0,"status":"completed" if d!=3 else "stopped","scanned":random.randint(40,90),"counts":{"applied":random.randint(4,12),"skipped_low_match":random.randint(2,9),"skipped_external":random.randint(1,4)}})
t.set_session(True)

import gui_app  # noqa: E402
from core.browser import find_local_browser_executable  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402
api = gui_app.Api(gui_app.MemoryLogHandler()); api._window = Mock()
PAGE = Path("ui/dist/index.html").resolve()
out = ROOT / "docs" / "readme" / "screenshots"
out.mkdir(parents=True, exist_ok=True)
with patch("gui_app.browser_name", return_value="Google Chrome"), sync_playwright() as p:
    b = p.chromium.launch(executable_path=find_local_browser_executable())
    for scheme in ("light",):
        pg = b.new_page(viewport={"width":1600,"height":1000}, device_scale_factor=1, color_scheme=scheme)
        pg.expose_function("callPython", lambda name, args: getattr(api, name)(*args))
        pg.add_init_script("window.pywebview = {api: new Proxy({}, {get: (_, name) => (...args) => window.callPython(name, args)})}")
        pg.goto(PAGE.as_uri()); pg.wait_for_timeout(2500)
        pg.screenshot(path=str(out/"dashboard.jpg"), type="jpeg", quality=86)
        names = {"Action required":"action-required","Applications":"applications","Automation":"automation","Interviews":"interviews","Analytics":"analytics","Settings":"settings"}
        for label,fn in names.items():
            try:
                pg.get_by_role("button", name=label).first.click(timeout=3000)
            except Exception:
                pg.get_by_text(label, exact=True).first.click(timeout=3000)
            pg.wait_for_timeout(1500)
            if fn=="interviews":
                try: pg.get_by_text("Interview kit").first.click(timeout=2000); pg.wait_for_timeout(800)
                except Exception: pass
            pg.screenshot(path=str(out/f"{fn}.jpg"), type="jpeg", quality=86)
    b.close()
print(f"Saved screenshots to {out}")
