"""Tests for search, settings, history and questionnaire logic (all data is invented)."""

from __future__ import annotations

import base64
import re
import csv
import json
import tempfile
import threading
import unittest
from email import message_from_bytes
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.error import HTTPError
from urllib.request import urlopen
from types import SimpleNamespace
from unittest.mock import patch

import config
from core import admins, email_templates, gmail, questionnaire
from core.job_export import export_jobs_csv
from core.job_scraper import build_search_url, extract_job_id_from_url, is_external_apply_label, parse_posted_age_hours
from core.questionnaire import QuestionItem, QuestionnaireSolver, ResolutionResult, _match_option
from core.resume_matcher import _fallback_keyword_score
from core.secret_store import GMAIL_TOKEN_KEY, get_secret, set_secret
from core.tracker import JobTracker
from tests import MEMORY_KEYRING

SCOPE_SEND = "openid email https://www.googleapis.com/auth/gmail.send"


class TestJobScraperHelpers(unittest.TestCase):
    def test_build_search_url(self) -> None:
        # Exact on purpose: adding k= or l= makes Naukri ignore the other filters.
        self.assertEqual(
            build_search_url("React Developer", "Hyderabad", experience=4, freshness_days=2),
            "https://www.naukri.com/react-developer-jobs-in-hyderabad?experience=4&jobAge=2",
        )
        self.assertTrue(build_search_url("React").startswith("https://www.naukri.com/react-jobs?"))

    def test_search_uses_current_experience_setting(self) -> None:
        with patch.object(config, "EXPERIENCE_YEARS", 9):
            self.assertIn("experience=9", build_search_url("x"))

    def test_posted_label_against_24_and_48_hour_limits(self) -> None:
        for label, in_24h, in_48h in [
            ("Just Now", True, True),
            ("Few Hours Ago", True, True),
            ("Today", True, True),
            ("5 hours ago", True, True),
            ("1 Day Ago", False, True),
            ("2 Days Ago", False, False),
            ("30+ Days Ago", False, False),
            ("3+ weeks ago", False, False),
            ("1 month ago", False, False),
        ]:
            with self.subTest(label=label):
                age = parse_posted_age_hours(label)
                self.assertEqual((age <= 24, age <= 48), (in_24h, in_48h))
        self.assertIsNone(parse_posted_age_hours("Hiring soon"))

    def test_extract_job_id_from_url(self) -> None:
        url = "https://www.naukri.com/job-listings-react-developer-acme-hyderabad-3-to-6-years-100000000001?src=x"
        self.assertEqual(extract_job_id_from_url(url), "100000000001")

    def test_is_external_apply_label(self) -> None:
        self.assertTrue(is_external_apply_label("Apply on company site"))
        self.assertFalse(is_external_apply_label("Apply"))


class TestSettings(unittest.TestCase):
    def setUp(self) -> None:
        MEMORY_KEYRING.items.clear()
        MEMORY_KEYRING.broken = False
        config.ensure_runtime_dirs()
        for path in config.DATA_DIR.glob("user_config*"):
            path.unlink()
        config.GEMINI_API_KEY = ""
        config.DRY_RUN = True

    tearDown = setUp

    def test_dry_run_is_the_default(self) -> None:
        self.assertTrue(config.load_user_config()["dry_run"])

    def test_saved_days_survive_the_new_hours_default(self) -> None:
        self.addCleanup(config.apply_user_config, {"freshness_unit": "hours", "freshness_value": 48})
        config.USER_CONFIG_FILE.write_text(json.dumps({"freshness_days": 7}), encoding="utf-8")
        cfg = config.load_user_config()
        self.assertEqual((cfg["freshness_value"], cfg["freshness_unit"], config.FRESHNESS_DAYS), (7, "days", 7))

    def test_secrets_are_not_written_to_disk(self) -> None:
        cfg = {**config.get_default_user_config(), "gemini_api_key": "FAKE-KEY"}
        self.assertTrue(config.save_user_config(cfg))
        text = config.USER_CONFIG_FILE.read_text(encoding="utf-8")
        self.assertNotIn("FAKE", text)
        self.assertEqual(config.load_user_config()["gemini_api_key"], "FAKE-KEY")
        config.save_user_config({**cfg, "gemini_api_key": ""})
        self.assertEqual(get_secret("gemini_api_key"), "")

    def test_old_plaintext_secrets_are_migrated(self) -> None:
        config.USER_CONFIG_FILE.write_text(json.dumps({"gemini_api_key": "OLD-PASS", "daily_cap": 5}), encoding="utf-8")
        cfg = config.load_user_config()
        self.assertEqual((cfg["gemini_api_key"], cfg["daily_cap"]), ("OLD-PASS", 5))
        self.assertEqual(get_secret("gemini_api_key"), "OLD-PASS")
        self.assertNotIn("OLD-PASS", config.USER_CONFIG_FILE.read_text(encoding="utf-8"))

    def test_migration_keeps_secret_when_store_is_unavailable(self) -> None:
        config.USER_CONFIG_FILE.write_text(json.dumps({"gemini_api_key": "OLD-PASS"}), encoding="utf-8")
        MEMORY_KEYRING.broken = True
        cfg = config.load_user_config()
        self.assertEqual(cfg["gemini_api_key"], "OLD-PASS")
        self.assertIn("OLD-PASS", config.USER_CONFIG_FILE.read_text(encoding="utf-8"))
        MEMORY_KEYRING.broken = False
        self.assertTrue(config.save_user_config(cfg))
        self.assertEqual(get_secret("gemini_api_key"), "OLD-PASS")

    def test_old_mail_server_settings_are_dropped(self) -> None:
        config.USER_CONFIG_FILE.write_text(json.dumps({"smtp_host": "smtp.gmail.com", "smtp_user": "a@example.com", "daily_cap": 5}), encoding="utf-8")
        cfg = config.load_user_config()
        self.assertNotIn("smtp_user", cfg)
        self.assertEqual(cfg["daily_cap"], 5)

    def test_damaged_settings_fall_back_to_dry_run(self) -> None:
        for content in ('{"dry_run": false, "gemini_api_key": "OLD-KEY", "daily_cap": 5', '{"dry_run": false, "daily_cap": "abc"}'):
            with self.subTest(content=content):
                config.DRY_RUN = False
                config.USER_CONFIG_FILE.write_text(content, encoding="utf-8")
                self.assertTrue(config.load_user_config()["dry_run"])
                self.assertTrue(config.DRY_RUN and config.SETTINGS_LOAD_FAILED)
                kept = config.USER_CONFIG_FILE.with_suffix(".corrupt").read_text(encoding="utf-8")
                self.assertIn("daily_cap", kept)
                self.assertNotIn("OLD-KEY", kept)

    def test_old_cookie_file_is_deleted(self) -> None:
        config.LEGACY_SESSION_FILE.write_text("{}", encoding="utf-8")
        config.ensure_runtime_dirs()
        self.assertFalse(config.LEGACY_SESSION_FILE.exists())


class TestExport(unittest.TestCase):
    def test_csv_is_readable_in_excel_and_safe(self) -> None:
        path = config.DATA_DIR / "out.csv"
        config.ensure_runtime_dirs()
        job = {"job_id": "1", "title": '=HYPERLINK("x")', "company": "Café", "status": "skipped_low_match", "reason": "40% match (< 65%)"}
        export_jobs_csv([job], path)
        self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbf"))
        with open(path, encoding="utf-8-sig", newline="") as fh:
            row = next(csv.DictReader(fh))
        self.assertEqual((row["Title"], row["Company"], row["Status"], row["Match"]), ("'=HYPERLINK(\"x\")", "Café", "Low match", "40%"))


class TestMatchWithoutAi(unittest.TestCase):
    RESUME = "Asha Test. Python developer, 4 years. Skills: Python, Django, FastAPI, PostgreSQL, Docker, AWS."
    PROSE = "We are hiring. You will build and maintain services with Python and Django, deploy with Docker on AWS, and mentor others."

    def test_suitable_and_unsuitable_candidates(self) -> None:
        skills = "Key Skills: Python, Django, Rest Api, PostgreSQL, Docker, AWS, Git\n"
        nursing = "Key Skills: Patient Care, ICU, Nursing, Medication\n"
        for title, jd, suitable in [
            ("Python Developer", skills + self.PROSE, True),
            ("Python Developer", self.PROSE, True),
            ("Staff Nurse", nursing + "Care for patients in our hospital.", False),
            ("Java Architect", "Key Skills: Java, Spring Boot, Kafka, Microservices, AWS\n" + "Lead Java teams.", False),
        ]:
            with self.subTest(title=title, jd=jd[:20]):
                score, _reason = _fallback_keyword_score(self.RESUME, title, jd)
                self.assertEqual(score >= 65, suitable, score)


class FakeResponse:
    def __init__(self, status: int, body: dict) -> None:
        self.status_code, self._body = status, body
        self.headers = {"Content-Type": "application/json"}

    def json(self) -> dict:
        return self._body

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class TestGmail(unittest.TestCase):
    def setUp(self) -> None:
        MEMORY_KEYRING.items.clear()
        gmail._cache.clear()
        self.enterContext(patch.multiple(config, GOOGLE_OAUTH_CLIENT_ID="client", GOOGLE_OAUTH_CLIENT_SECRET="shh", GMAIL_ADDRESS=""))

    def sign_in(self, granted: str = SCOPE_SEND) -> tuple[str, str]:
        """Plays Google: follows the sign-in address back to the app's one-time local page."""
        seen: dict[str, str] = {}

        def browser(url: str) -> None:
            query = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
            seen.update(query)
            def visit(state: str, code: str) -> None:
                try:
                    urlopen(f"{query['redirect_uri']}?" + urlencode({"state": state, "code": code, "scope": granted})).read()
                except HTTPError:
                    pass  # A page that is not this sign-in's gets "not found".

            # Another page knocking first must not be taken for Google's answer.
            def both() -> None:
                visit("someone-else", "stolen")
                visit(query["state"], "the-code")

            threading.Thread(target=both).start()

        token = FakeResponse(200, {"access_token": "at", "refresh_token": "rt", "expires_in": 3600})
        with (
            patch.object(gmail.requests, "post", return_value=token) as post,
            patch.object(gmail.requests, "get", return_value=FakeResponse(200, {"email": "me@gmail.com", "given_name": "Asha"})),
        ):
            result = gmail.connect(open_url=browser)
        self.assertEqual(seen["code_challenge_method"], "S256")
        self.assertEqual(post.call_args.kwargs["data"]["code"], "the-code")
        self.assertIn("code_verifier", post.call_args.kwargs["data"])
        return result

    def test_sign_in_keeps_the_token_in_the_credential_store_only(self) -> None:
        self.assertEqual(self.sign_in(), ("me@gmail.com", "Asha"))
        self.assertEqual(get_secret(GMAIL_TOKEN_KEY), "rt")

    def test_sign_in_without_send_permission_is_refused(self) -> None:
        with self.assertRaises(gmail.GmailError):
            self.sign_in(granted="openid email")
        self.assertEqual(get_secret(GMAIL_TOKEN_KEY), "")

    def test_send_refreshes_and_attaches_the_pictures(self) -> None:
        set_secret(GMAIL_TOKEN_KEY, "rt")
        replies = [FakeResponse(200, {"access_token": "fresh", "expires_in": 3600}), FakeResponse(200, {"id": "1"})]
        with patch.object(config, "GMAIL_ADDRESS", "me@gmail.com"), patch.object(gmail.requests, "post", side_effect=replies) as post:
            gmail.send(to="me@gmail.com", subject="Hi", html='<img src="cid:logo"><img src="cid:rocket">', text="Hi", images={"logo": b"PNG", "rocket": b"PNG"})
        sent = post.call_args
        self.assertEqual(sent.kwargs["headers"]["Authorization"], "Bearer fresh")
        message = message_from_bytes(base64.urlsafe_b64decode(sent.kwargs["json"]["raw"]))
        self.assertEqual([part.get_content_type() for part in message.walk()], ["multipart/alternative", "text/plain", "multipart/related", "text/html", "image/png", "image/png"])
        self.assertEqual([part["Content-ID"] for part in message.walk() if part.get_content_type() == "image/png"], ["<logo>", "<rocket>"])

    def test_removed_access_says_to_connect_again(self) -> None:
        set_secret(GMAIL_TOKEN_KEY, "rt")
        with patch.object(config, "GMAIL_ADDRESS", "me@gmail.com"), patch.object(gmail.requests, "post", return_value=FakeResponse(400, {"error": "invalid_grant"})):
            with self.assertRaisesRegex(gmail.GmailDisconnected, "Connect Gmail again"):
                gmail.send(to="me@gmail.com", subject="Hi", html="", text="")


class TestAdmins(unittest.TestCase):
    def test_only_listed_gmail_accounts_are_admins(self) -> None:
        with patch.dict(admins.ADMINS, {"Builder": admins.fingerprint("builder@gmail.com"), "Not set yet": ""}, clear=True):
            self.assertTrue(admins.is_admin(" Builder@Gmail.com "))
            self.assertFalse(admins.is_admin("someone@gmail.com"))
            self.assertFalse(admins.is_admin(""), "an empty line in the list must not let everyone in")

    def test_the_list_holds_fingerprints_not_addresses(self) -> None:
        for value in admins.ADMINS.values():
            self.assertRegex(value, r"^([0-9a-f]{64})?$")


class TestEmailTemplates(unittest.TestCase):
    JOBS = [
        {"title": "<b>Dev</b>", "company": "Acme", "url": "https://www.naukri.com/1", "status": "applied", "reason": "81% match"},
        {"title": "QA", "company": "Beta", "url": "javascript:alert(1)", "status": "unconfirmed", "reason": ""},
        {"title": "SRE", "company": "Gamma", "url": "https://gamma.example/jobs", "status": "skipped_external", "reason": ""},
        {"title": "PM", "company": "Delta", "url": "https://www.naukri.com/4", "status": "ai_limit", "reason": ""},
        {"title": "BA", "company": "Eps", "url": "https://www.naukri.com/5", "status": "failed", "reason": ""},
    ]

    def test_summary_counts_and_escapes_job_details(self) -> None:
        context = email_templates.summary_context(self.JOBS)
        self.assertEqual(context["counts"], {"applied": 1, "unconfirmed": 1, "action": 1, "skipped": 1, "failed": 1, "portal": 1})
        self.assertEqual((context["applied"][0]["initial"], context["update"]), ("A", None))
        html = email_templates.render_summary(context)
        self.assertIn("&lt;b&gt;Dev&lt;/b&gt;", html)
        self.assertIn("\u2022 81% match", html)
        self.assertNotIn("Nothing was applied", html)
        self.assertNotIn("is out.", html)
        self.assertNotIn("javascript:", html)
        self.assertNotIn("{{", html)
        self.assertIn("Today's job applications: 1 applied, 1 need you", email_templates.summary_subject(context))

    def test_empty_day_hides_the_lists(self) -> None:
        html = email_templates.render_summary(email_templates.summary_context([]))
        self.assertNotIn("Need your attention", html)
        self.assertNotIn("need your answer", html)
        self.assertIn("Nothing was applied", html)

    def test_newer_release_shows_a_download_banner(self) -> None:
        context = email_templates.summary_context([], update={"version": "2.1.0", "url": "https://github.com/JoelNada/Naukri-Job-Assistant/releases/latest"})
        html = email_templates.render_summary(context)
        self.assertIn("Version 2.1.0 is out.", html.replace("<!-- -->", ""))
        self.assertIn("Version 2.1.0 is out", email_templates.summary_text(context))

    def test_every_picture_an_email_shows_is_attached(self) -> None:
        for html in (email_templates.render_summary(email_templates.summary_context(self.JOBS)), email_templates.render_welcome("Asha", "me@gmail.com")):
            shown = set(re.findall(r"cid:([a-z0-9-]+)", html))
            self.assertTrue(shown)
            self.assertEqual(set(email_templates.pictures_for(html)), shown)

    def test_welcome_names_the_user(self) -> None:
        html = email_templates.render_welcome("Asha", "me@gmail.com")
        self.assertIn(">Asha<", html)
        self.assertIn("me@gmail.com", html)


class TestOptionMatching(unittest.TestCase):
    def test_picks_only_an_option_that_is_true(self) -> None:
        cases = [
            ("30 Days", ["More than 30 days", "30 days or less"], "30 days or less"),
            ("12 LPA", ["5-10 LPA", "10-15 LPA", "15-20 LPA"], "10-15 LPA"),
            ("5", ["1-3 years", "3-6 years", "6-10 years"], "3-6 years"),
            ("7", ["0-5", "5+"], "5+"),
            ("30", ["No more than 30 days", "Above 30 days"], "No more than 30 days"),
            ("4", ["0-4 years", "4-6 years"], None),  # both fit, so do not guess
            ("12", ["1-3", "3-6"], None),
            ("No", ["Not sure", "Yes"], None),
            ("No", ["Yes, no problem", "No, I cannot"], "No, I cannot"),
            ("yes", ["Yes", "No"], "Yes"),
        ]
        for desired, options, expected in cases:
            with self.subTest(desired=desired, options=options):
                self.assertEqual(_match_option(desired, options), expected)


class TestQuestionnaireSolver(unittest.TestCase):
    def setUp(self) -> None:
        patcher = patch.object(questionnaire, "_LEGACY_QA_RULES", [])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.solver = QuestionnaireSolver(gemini_api_key="")

    def test_ai_is_not_asked_for_blank_personal_facts(self) -> None:
        prompts = [
            "What is your current CTC?",
            "Expected salary in LPA",
            "What is your notice period?",
            "How soon can you join?",
            "Are you willing to relocate to Pune?",
        ]
        with (
            patch.object(config, "CANDIDATE_PROFILE", {}),
            patch.object(self.solver, "resolve_stage2_llm") as llm,
        ):
            for prompt in prompts:
                with self.subTest(prompt=prompt):
                    self.assertIsNone(self.solver.solve(QuestionItem(prompt)).answer)
            llm.assert_not_called()

    def test_ai_answers_when_fact_is_filled_in(self) -> None:
        answer = ResolutionResult("30", "llm", 90.0)
        with (
            patch.object(config, "CANDIDATE_PROFILE", {"notice_period": "30 Days"}),
            patch.object(self.solver, "resolve_stage2_llm", return_value=answer),
        ):
            self.assertEqual(self.solver.solve(QuestionItem("What is your notice period?")).answer, "30")

    def test_saved_rules_still_answer(self) -> None:
        rules = [SimpleNamespace(prompts=["notice period"], answer="30 Days", numeric_answer="30")]
        with patch.object(questionnaire, "_LEGACY_QA_RULES", rules), patch.object(config, "CANDIDATE_PROFILE", {}):
            self.assertEqual(self.solver.solve(QuestionItem("Official notice period?")).answer, "30 Days")
            self.assertEqual(self.solver.solve(QuestionItem("Notice period in days", "number")).answer, "30")

    def test_safe_skip_unknown_question_without_llm(self) -> None:
        res = self.solver.solve(QuestionItem("What is your favorite constellation?"))
        self.assertIsNone(res.answer)
        self.assertEqual(res.source, "unknown")


class TestJobTracker(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "applied_jobs.json"

    def _record(self, job_id: str, status: str, reason: str = "") -> None:
        JobTracker(self.path).record_job(
            job_id=job_id, title="Dev", company="Acme", url="https://www.naukri.com/x", query="q", status=status, reason=reason
        )

    def test_daily_cap_survives_restarts_and_counts_unconfirmed(self) -> None:
        self._record("1", "applied")
        self._record("2", "unconfirmed")
        self._record("3", "dry_run")
        self._record("4", "failed")
        self.assertEqual(JobTracker(self.path).remaining_daily_quota(5), 3)

    def test_retrying_an_unconfirmed_job_never_frees_quota(self) -> None:
        for retry, expected in [("dry_run", "unconfirmed"), ("failed", "unconfirmed"), ("already_applied_on_site", "applied")]:
            with self.subTest(retry=retry):
                self._record(retry, "unconfirmed")
                self._record(retry, retry)
                self.assertEqual(JobTracker(self.path).data["jobs"][retry]["status"], expected)
        self.assertEqual(JobTracker(self.path).remaining_daily_quota(5), 2)

    def test_which_jobs_are_not_tried_again(self) -> None:
        for job_id, status, reason, done in [
            ("1", "applied", "", True),
            ("2", "skipped_external", "Apply on company site", True),
            ("3", "dry_run", "", False),
            ("4", "blocked", "", False),
            ("5", "unconfirmed", "", False),
            ("6", "skipped_external", "403 Access Denied", False),  # saved by older versions
        ]:
            self._record(job_id, status, reason)
            self.assertEqual(JobTracker(self.path).already_processed(job_id), done, status)

    def test_a_crash_during_recovery_loses_nothing(self) -> None:
        details = {"job_id": "1", "title": "Dev", "company": "Acme", "url": "u", "query": "q"}
        for saves in (1, 2):
            with self.subTest(saves=saves), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "history.json"
                tracker = JobTracker(path)
                tracker.begin_run({"started_at": "2026-01-02T10:00:00", "counts": {}})
                tracker.begin_application(**details)
                save = JobTracker.save

                def crash(self, last=saves, save=save, calls=[]) -> None:  # noqa: B006
                    calls.append(1)
                    if len(calls) == last:
                        raise KeyboardInterrupt
                    save(self)

                with patch.object(JobTracker, "save", crash), self.assertRaises(KeyboardInterrupt):
                    JobTracker(path).recover_interrupted()
                JobTracker(path).recover_interrupted()
                after = JobTracker(path)
                self.assertEqual(after.get_job("1")["status"], "unconfirmed")
                self.assertEqual([run["status"] for run in after.get_runs()], ["failed"])

    def test_daily_run_guard(self) -> None:
        tracker = JobTracker(self.path)
        self.assertFalse(tracker.has_completed_run_today())
        tracker.mark_run_completed()
        self.assertTrue(JobTracker(self.path).has_completed_run_today())

    def test_damaged_history_is_kept(self) -> None:
        self._record("1", "applied")
        damaged = self.path.read_text(encoding="utf-8")[:-10]
        self.path.write_text(damaged, encoding="utf-8")
        self._record("2", "applied")
        backups = list(self.path.parent.glob("*.corrupt-*"))
        self.assertEqual([b.read_text(encoding="utf-8") for b in backups], [damaged])


if __name__ == "__main__":
    unittest.main()
