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

    def test_resume_reader_caching_normalization_and_compaction(self) -> None:
        import zipfile

        ai.GATE.reset()

        with tempfile.TemporaryDirectory() as folder:
            # 1. DOCX paragraph preservation + caching + invalidation on rewrite
            docx_path = Path(folder) / "resume.docx"
            xml = (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                '<w:body><w:p><w:r><w:t>Jane Doe</w:t></w:r></w:p>'
                '<w:p><w:r><w:t>React Developer</w:t></w:r></w:p></w:body></w:document>'
            )
            with zipfile.ZipFile(docx_path, "w") as zf:
                zf.writestr("word/document.xml", xml)
            self.assertEqual(questionnaire.extract_resume_text(docx_path), "Jane Doe\nReact Developer")
            with patch("zipfile.ZipFile", side_effect=AssertionError("should use cache")):
                self.assertEqual(questionnaire.extract_resume_text(docx_path), "Jane Doe\nReact Developer")

            # 2. Normalization of extracted profile fields & URL safety
            fake_json = (
                '{"search_queries": ["React Dev", "react dev", "Frontend", "UI", "Full Stack", "Web", "Extra"],'
                ' "experience_years": "4 years", "skills": ["React", "TypeScript", "React"],'
                ' "linkedin_url": "javascript:alert(1)", "github_url": "https://github.com/janedoe"}'
            )
            pdf_path = Path(folder) / "scanned.pdf"
            pdf_path.write_bytes(b"%PDF-1.4 tiny")
            fake_reply = MagicMock(text=fake_json)
            fake_client = MagicMock()
            fake_client.models.generate_content.return_value = fake_reply
            with (
                patch.object(questionnaire, "create_genai_client", return_value=fake_client),
                patch.object(questionnaire, "extract_resume_text", return_value="1 / 2"),
                patch.object(questionnaire, "_extract_pdf_uris", return_value=["https://linkedin.com/in/janedoe"]),
            ):
                extracted = questionnaire.extract_profile_and_keywords_from_resume(pdf_path, "fake-key")  # pragma: allowlist secret
            self.assertEqual(extracted["experience_years"], 4)
            self.assertEqual(extracted["skills"], "React, TypeScript")
            self.assertEqual(len(extracted["search_queries"]), 6)
            self.assertEqual(extracted["linkedin_url"], "https://linkedin.com/in/janedoe")
            self.assertEqual(extracted["github_url"], "https://github.com/janedoe")
            # Confirm scanned/tiny-text PDF used multipart bytes fallback
            sent_contents = fake_client.models.generate_content.call_args.kwargs["contents"]
            self.assertIsInstance(sent_contents, list)

            # 3. Oversized scanned PDF refused cleanly
            with (
                patch.object(questionnaire, "create_genai_client", return_value=fake_client),
                patch.object(questionnaire, "extract_resume_text", return_value=""),
                patch.object(questionnaire, "_MAX_PDF_UPLOAD_BYTES", 5),
            ):
                with self.assertRaises(ValueError):
                    questionnaire.extract_profile_and_keywords_from_resume(pdf_path, "fake-key")  # pragma: allowlist secret

            # 4. Batch prompt compacts noisy HTML blank lines/spaces
            job = JobListing("1", "React Developer", "Acme", "", "", "https://www.naukri.com/1", "React")
            noisy = "Intro   line\n\n\n\n\n" + ("   \n" * 100) + "React TypeScript"
            prompt = resume_matcher._batch_prompt("Jane   Doe\n\n\n\nReact", [(job, noisy)])
            self.assertIn("React TypeScript", prompt)
            self.assertNotIn("\n\n\n", prompt)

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

    def test_title_relevance_blocks_testers_and_unrelated_stacks(self) -> None:
        queries = (
            "React Developer",
            "Frontend Developer",
            "Web Developer",
            "Full Stack Developer",
            "Java Developer",
            "MERN Stack Developer",
        )
        # Should pass
        for good in (
            "Senior ReactJS Developer",
            "Front-End Engineer",
            "UI Developer",
            "Full-Stack Engineer",
            "Java Developer",
            "MERN Stack Developer",
            "Web Developer",
        ):
            self.assertIsNone(base.check_title_relevance(good, queries), good)
        # Should be skipped
        for bad in (
            "Python Developer",
            "QA Automation Tester",
            "Selenium Tester - Java",
            "Manual Testing Engineer",
            "SDET - Full Stack",
            "Salesforce Developer",
        ):
            self.assertIsNotNone(base.check_title_relevance(bad, queries), bad)
        # QA queries themselves still allow QA/tester titles
        self.assertIsNone(base.check_title_relevance("QA Automation Tester", ("QA Tester",)))
        # Feed matcher also blocks QA/tester titles for developer queries
        self.assertIsNone(base.matches_query_filter("QA Automation Tester", ("Java", "Selenium"), "Java automation", queries))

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
                JobListing("2", "Internal Tools React Engineer", "Razorpay", "", "", "https://www.naukri.com/2", "React"),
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
                    SEARCH_QUERIES=["React"],
                    EXCLUDED_COMPANIES=[],
                    EXCLUDED_TITLE_WORDS=["intern"],
                    ENABLE_PROFILE_REFRESH=False,
                    RESUME_MATCH_FILTER_ENABLED=False,
                    MIN_DELAY_SECONDS=0.0,
                    MAX_DELAY_SECONDS=0.0,
                    GMAIL_ADDRESS="",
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


class TestInAppUpdater(unittest.TestCase):
    def test_parse_checksum_and_verify_sha256(self) -> None:
        import hashlib
        from core import updates

        payload = b"fake-installer-bytes"
        expected = hashlib.sha256(payload).hexdigest()
        sums = f"{expected}  NaukriJobAssistant_Setup.exe\n{'0' * 64} *naukri-job-assistant_amd64.deb\n"
        self.assertEqual(updates.parse_checksum(sums, "NaukriJobAssistant_Setup.exe"), expected)
        self.assertEqual(updates.parse_checksum(sums, "naukri-job-assistant_amd64.deb"), "0" * 64)
        self.assertIsNone(updates.parse_checksum(sums, "missing.exe"))

        with tempfile.TemporaryDirectory() as folder:
            f = Path(folder) / "setup.exe"
            f.write_bytes(payload)
            self.assertTrue(updates.verify_file_sha256(f, expected))
            self.assertFalse(updates.verify_file_sha256(f, "f" * 64))

    def test_download_and_install_verifies_checksum_and_handles_fallback(self) -> None:
        import hashlib
        from core import updates

        checker = updates.UpdateChecker()
        name = updates.installer_name()
        checker.available = {"version": "99.0.0", "notes": [], "url": f"{updates.RELEASES_URL}download/v99.0.0/{name}", "checksum_url": None, "canInstall": False}
        self.assertEqual(checker.start_install(), "fallback_browser")

        good_bytes = b"verified-setup-binary"
        good_sha = hashlib.sha256(good_bytes).hexdigest()
        sums_reply = MagicMock(text=f"{good_sha}  {name}\n")
        sums_reply.raise_for_status = MagicMock()

        def make_stream(data: bytes) -> MagicMock:
            resp = MagicMock()
            resp.headers = {"Content-Length": str(len(data))}
            resp.raise_for_status = MagicMock()
            resp.iter_content.return_value = [data]
            resp.__enter__.return_value = resp
            resp.__exit__.return_value = False
            return resp

        with tempfile.TemporaryDirectory() as folder:
            # Mismatch must fail and never launch Popen
            with (
                patch.object(updates.tempfile, "gettempdir", return_value=folder),
                patch.object(updates.requests, "get", side_effect=[sums_reply, make_stream(b"tampered")]),
                patch.object(updates.subprocess, "Popen") as popen_mock,
            ):
                checker._download_and_install(
                    f"{updates.RELEASES_URL}download/v99.0.0/{name}",
                    f"{updates.RELEASES_URL}download/v99.0.0/SHA256SUMS.txt",
                    name,
                    lambda: None,
                )
            self.assertEqual(checker.get_progress()["state"], "error")
            self.assertIn("checksum", checker.get_progress()["message"].lower())
            popen_mock.assert_not_called()

            # Valid checksum on Windows launches Inno Setup silently with /relaunch=1 and calls close callback
            closed = []
            with (
                patch.object(updates.tempfile, "gettempdir", return_value=folder),
                patch.object(updates.sys, "platform", "win32"),
                patch.object(updates.time, "sleep", lambda _s: None),
                patch.object(updates.requests, "get", side_effect=[sums_reply, make_stream(good_bytes)]),
                patch.object(updates.subprocess, "Popen") as popen_mock,
            ):
                checker._download_and_install(
                    f"{updates.RELEASES_URL}download/v99.0.0/{name}",
                    f"{updates.RELEASES_URL}download/v99.0.0/SHA256SUMS.txt",
                    name,
                    lambda: closed.append(True),
                )
            self.assertEqual(checker.get_progress()["state"], "installing")
            self.assertEqual(closed, [True])
            args = popen_mock.call_args.args[0]
            self.assertIn("/SILENT", args)
            self.assertIn("/relaunch=1", args)


if __name__ == "__main__":
    unittest.main()
