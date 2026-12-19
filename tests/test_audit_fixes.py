"""Regression tests for bugs found during the multi-portal & AI fallback audit."""

from __future__ import annotations

import csv
import io
import tempfile
import unittest
import urllib.error
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import config
from core import ai, background, insights, interview_prep, job_export, questionnaire, resume_matcher, runner
from core.portals import base, indeed
from core.portals.base import ApplyOutcome, JobListing
from core.questionnaire import QuestionItem, QuestionnaireSolver, save_user_answer
from core.settings_form import SettingsError, merge_settings
from core.tracker import JobTracker


class TestSavedAnswerSafety(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.answers_file = Path(tmp.name) / "saved_answers.json"
        p = patch.object(config, "SAVED_ANSWERS_FILE", self.answers_file)
        p.start()
        self.addCleanup(p.stop)

    def test_rejects_false_positive_fuzzy_and_substring_matches(self) -> None:
        save_user_answer("What is your current CTC?", "10 LPA")
        save_user_answer("Are you willing to relocate to Hyderabad?", "Yes")
        save_user_answer("Do you have experience in Docker?", "Yes")
        save_user_answer("Experience", "5 years")

        solver = QuestionnaireSolver()
        self.assertIsNone(solver.resolve_saved_answer(QuestionItem("What is your expected CTC?", "text")))
        self.assertIsNone(solver.resolve_saved_answer(QuestionItem("Are you willing to relocate to London?", "radio", ["Yes", "No"])))
        self.assertIsNone(solver.resolve_saved_answer(QuestionItem("Do you have experience in Kubernetes?", "radio", ["Yes", "No"])))
        self.assertIsNone(solver.resolve_saved_answer(QuestionItem("Years of experience with Kubernetes?", "text")))
        # Exact match still succeeds
        self.assertEqual(solver.resolve_saved_answer(QuestionItem("What is your current CTC?", "text")).answer, "10 LPA")

    def test_checkbox_semicolon_and_number_ambiguity(self) -> None:
        save_user_answer("Select clouds", "AWS; GCP; AWS")
        save_user_answer("Years range", "3 to 5 years")
        solver = QuestionnaireSolver()
        self.assertEqual(
            solver.resolve_saved_answer(QuestionItem("Select clouds", "checkbox", ["AWS", "Azure", "GCP"])).answer,
            "AWS, GCP",
        )
        self.assertIsNone(solver.resolve_saved_answer(QuestionItem("Years range", "number")))


class TestAiFallbackFixes(unittest.TestCase):
    def setUp(self) -> None:
        ai.GATE.reset()

    def test_providers_define_needs_key(self) -> None:
        for pid, meta in config.AI_FALLBACK_PROVIDERS.items():
            self.assertIn("needs_key", meta, pid)
        self.assertFalse(config.AI_FALLBACK_PROVIDERS["ollama"]["needs_key"])
        self.assertFalse(config.AI_FALLBACK_PROVIDERS["none"]["needs_key"])
        self.assertTrue(config.AI_FALLBACK_PROVIDERS["groq"]["needs_key"])

    def test_non_quota_backup_error_not_swallowed_and_gemini_circuit_breaks(self) -> None:
        gemini_client = MagicMock()
        gemini_client.models.generate_content.side_effect = RuntimeError("429 quota exceeded per day limit: 0")
        with (
            patch.multiple(
                config,
                AI_FALLBACK_PROVIDER="groq",
                AI_FALLBACK_API_KEY="gsk_secret1234567890",  # pragma: allowlist secret
                AI_FALLBACK_MODEL="llama-3.3-70b-versatile",
                AI_FALLBACK_BASE_URL="https://api.groq.com/openai/v1",
            ),
            patch.object(ai, "send_openai_compatible", side_effect=RuntimeError("HTTP 401 unauthorized")),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                ai.GATE.send(gemini_client, "hello", in_run=False)
            self.assertNotIsInstance(ctx.exception, ai.AiLimitError)
            self.assertEqual(gemini_client.models.generate_content.call_count, 1)
            # Second call skips exhausted Gemini and goes directly to backup
            with self.assertRaises(RuntimeError):
                ai.GATE.send(gemini_client, "hello again", in_run=False)
            self.assertEqual(gemini_client.models.generate_content.call_count, 1)

    def test_http_error_redacts_api_key_and_rejects_remote_http(self) -> None:
        with self.assertRaises(ValueError):
            ai.send_openai_compatible("hi", base_url="http://api.example.com/v1", model="m", api_key="secret-xyz")  # pragma: allowlist secret
        err = urllib.error.HTTPError(
            "https://api.groq.com/openai/v1/chat/completions",
            401,
            "Unauthorized",
            {},
            io.BytesIO(b"Invalid key gsk_testsecret123456 provided"),  # pragma: allowlist secret
        )
        with patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(RuntimeError) as ctx:
                ai.send_openai_compatible("hi", base_url="https://api.groq.com/openai/v1", model="m", api_key="gsk_testsecret123456")  # pragma: allowlist secret
        self.assertNotIn("gsk_testsecret123456", str(ctx.exception))


class TestSettingsAndConfigFixes(unittest.TestCase):
    def test_daily_cap_and_naukri_override_stay_synced(self) -> None:
        base_cfg = config.get_default_user_config()
        step1 = merge_settings(base_cfg, {"portal_settings": {"naukri": {"daily_cap": 15}}})
        self.assertEqual(step1["daily_cap"], 15)
        self.assertEqual(step1["portal_settings"]["naukri"]["daily_cap"], 15)

        step2 = merge_settings(step1, {"daily_cap": 25})
        self.assertEqual(step2["daily_cap"], 25)
        self.assertEqual(step2["portal_settings"]["naukri"]["daily_cap"], 25)

    def test_merge_settings_validates_types_delays_and_urls(self) -> None:
        base_cfg = config.get_default_user_config()
        with self.assertRaises(SettingsError):
            merge_settings(base_cfg, {"search_queries": "Python"})
        with self.assertRaises(SettingsError):
            merge_settings(base_cfg, {"candidate_profile": "bad"})
        with self.assertRaises(SettingsError):
            merge_settings(base_cfg, {"portal_settings": {"naukri": {"min_delay_seconds": 30, "max_delay_seconds": 10}}})
        with self.assertRaises(SettingsError):
            merge_settings(base_cfg, {"ai_fallback_provider": "custom", "ai_fallback_base_url": "http://remote.example.com/v1"})

    def test_partial_apply_user_config_preserves_hours(self) -> None:
        with patch.multiple(config, FRESHNESS_UNIT="hours", FRESHNESS_VALUE=12, FRESHNESS_DAYS=1, DAILY_CAP=35):
            config.apply_user_config({"daily_cap": 10})
            self.assertEqual(config.FRESHNESS_UNIT, "hours")
            self.assertEqual(config.FRESHNESS_VALUE, 12)


class TestExportInsightsAndParsingFixes(unittest.TestCase):
    def test_csv_formula_and_match_percent_fixes(self) -> None:
        self.assertEqual(job_export.match_percent("Unknown question: Are you a 100% match?"), "")
        self.assertEqual(job_export.match_percent("[82% Match] Direct apply"), "82%")
        self.assertEqual(job_export._safe_cell(0), "0")
        self.assertEqual(job_export._safe_cell(" =HYPERLINK('http://x')"), "' =HYPERLINK('http://x')")
        self.assertEqual(job_export._safe_cell("\n=1+1"), "'\n=1+1")
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "jobs.csv"
            job_export.export_jobs_csv(
                [{"job_id": "1", "title": "Dev", "company": "Co", "status": "applied", "url": "javascript:alert(1)", "timestamp": "2026-12-01T10:00:00"}],
                out,
            )
            rows = list(csv.reader(out.open(encoding="utf-8-sig")))
            self.assertEqual(rows[1][-1], "")

    def test_insights_handles_malformed_and_future_dates(self) -> None:
        res = insights.build_insights(
            [
                {"job_id": "1", "status": "applied", "timestamp": "not-a-date"},
                {"job_id": "2", "status": "failed", "timestamp": "2099-01-01T00:00:00"},
                {"job_id": "3", "status": "applied", "timestamp": "2026-12-10T10:00:00", "query": "Python"},
            ],
            today=date(2026, 12, 15),
        )
        self.assertEqual(res["kpis"]["applications"]["value"], 1)
        self.assertEqual(res["outcomes"], [{"label": "Applied", "count": 1}])

    def test_matcher_and_interview_prep_parsing(self) -> None:
        self.assertIn(".net", resume_matcher._tokens("Senior .NET Developer"))
        score, _ = resume_matcher._fallback_keyword_score("Python Java Django", "Python Developer", "Key Skills: Python,Java,Django")
        self.assertEqual(score, 85)
        parsed = resume_matcher._parse_scores('Note [info]: [{"job": 1, "score": 80, "reason": "Good"}, {"job": 2, "score": true, "reason": "Bad"}]', 2)
        self.assertIn(1, parsed)
        self.assertNotIn(2, parsed)
        prep = interview_prep.parse_prep('Here is JSON {ok}: {"summary": "Good", "questions": [{"question": "Q1?", "why": "W", "points": ["P1"]}]}')
        self.assertEqual(len(prep["questions"]), 1)

    def test_missing_personal_fact_avoids_false_positives(self) -> None:
        with patch.object(config, "CANDIDATE_PROFILE", {k: "" for k in config.CANDIDATE_PROFILE}):
            self.assertIsNone(questionnaire.missing_personal_fact("Have you read our privacy notice?"))
            self.assertIsNone(questionnaire.missing_personal_fact("When did you join your last company?"))
            self.assertEqual(questionnaire.missing_personal_fact("In your current company, what is your expected salary?"), "Expected CTC")


class TestPortalsTrackerAndRunnerFixes(unittest.TestCase):
    def test_dedupe_key_and_feed_filters(self) -> None:
        self.assertNotEqual(
            base.make_dedupe_key("Acme", "Senior Software Engineer - Frontend"),
            base.make_dedupe_key("Acme", "Senior Software Engineer - Backend"),
        )
        self.assertEqual(
            base.make_dedupe_key("Acme", "React Developer - Hyderabad"),
            base.make_dedupe_key("Acme", "React Developer - Remote"),
        )
        self.assertIsNone(base.matches_query_filter("Vue.js Engineer", (), "", ("Node.js Developer",)))
        self.assertIsNone(base.matches_query_filter("Python Full Stack Developer", (), "", ("Java Full Stack Developer",)))
        self.assertFalse(base.matches_location_filter("Goal oriented role", ("goa",)))
        self.assertTrue(base.matches_location_filter("Goa, India", ("goa",)))

    def test_indeed_fccid_and_api_success_guards(self) -> None:
        self.assertEqual(indeed.extract_job_id_from_url("https://in.indeed.com/rc/clk?fccid=abcd1234ef56&cmp=Acme"), "")
        self.assertEqual(indeed.extract_job_id_from_url("https://in.indeed.com/viewjob?jk=abcd1234ef56"), "abcd1234ef56")
        self.assertFalse(indeed._is_apply_api_success("https://evil.example.com/submitapplication", "POST", 200))
        self.assertFalse(indeed._is_apply_api_success("https://smartapply.indeed.com/submitapplication/draft", "POST", 200))
        self.assertTrue(indeed._is_apply_api_success("https://smartapply.indeed.com/submitapplication", "POST", 200))

    def test_tracker_lookup_key_avoids_cross_portal_collision(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            tracker = JobTracker(Path(folder) / "applied_jobs.json")
            tracker.record_job(job_id="12345", title="Naukri Role", company="A", url="https://www.naukri.com/1", query="Py", status="applied", platform="naukri")
            tracker.record_job(job_id="12345", title="Foundit Role", company="B", url="https://www.foundit.in/1", query="Py", status="dry_run", platform="foundit")
            self.assertEqual(tracker.get_job("12345", platform="naukri")["title"], "Naukri Role")
            self.assertEqual(tracker.get_job("12345", platform="foundit")["title"], "Foundit Role")

    def test_runner_word_boundary_exclusions(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            tracker = JobTracker(Path(folder) / "applied_jobs.json")
            jobs = [
                JobListing("1", "React Intern", "Razorpay", "", "", "https://www.naukri.com/1", "React"),
                JobListing("2", "Internal Tools Engineer", "Razorpay", "", "", "https://www.naukri.com/2", "React"),
            ]
            fake_ctx = MagicMock()
            fake_ctx.__enter__.return_value = (None, MagicMock())
            fake_ctx.__exit__.return_value = False
            apply_mock = MagicMock(return_value=ApplyOutcome("applied", "ok"))
            automation = runner.AutomationRunner(tracker)
            with (
                patch.object(runner, "open_browser", return_value=fake_ctx),
                patch.object(runner, "verify_session", return_value=True),
                patch.object(runner, "collect_jobs", return_value=jobs),
                patch.object(runner, "safe_apply_to_job", apply_mock),
                patch.multiple(
                    config,
                    ENABLED_PORTALS=["naukri"],
                    EXCLUDED_COMPANIES=[],
                    EXCLUDED_TITLE_WORDS=["intern"],
                    ENABLE_PROFILE_REFRESH=False,
                    RESUME_MATCH_FILTER_ENABLED=False,
                    MIN_DELAY_SECONDS=0.0,
                    MAX_DELAY_SECONDS=0.0,
                    SMTP_USER="",
                ),
            ):
                automation.run_here(dry_run=False)
            self.assertEqual(tracker.get_job("1")["status"], "skipped_filtered")
            self.assertEqual(tracker.get_job("2")["status"], "applied")

    def test_background_allows_feed_portal_when_queries_empty(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            fake_tracker = JobTracker(Path(folder) / "applied_jobs.json")
            with (
                patch.object(background, "JobTracker", return_value=fake_tracker),
                patch.object(background, "has_saved_profile", return_value=True),
                patch.object(background, "AutomationRunner") as runner_cls,
                patch.multiple(config, ENABLED_PORTALS=["naukri", "instahyre"], SEARCH_QUERIES=[]),
            ):
                inst = runner_cls.return_value
                inst.error = None
                code = background.run_once(dry_run=True)
            self.assertEqual(code, 0)
            self.assertEqual(inst.run_here.call_args.kwargs["portals"], ["instahyre"])


if __name__ == "__main__":
    unittest.main()
