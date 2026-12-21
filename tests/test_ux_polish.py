"""Tests for UX polish: saved Q&A memory, exclusion filters, resume link autofill, dismiss, and multi-portal CLI."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import config
import gui_app
import main as cli_main
import save_session
from core import questionnaire, runner
from core.insights import job_view
from core.portals.base import ApplyOutcome, JobListing
from core.questionnaire import QuestionItem, QuestionnaireSolver, load_saved_answers, save_user_answer
from core.settings_form import merge_settings, settings_view
from core.tracker import JobTracker


class TestSavedAnswerMemory(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.answers_file = Path(tmp.name) / "saved_answers.json"
        patcher = patch.object(config, "SAVED_ANSWERS_FILE", self.answers_file)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_save_and_reuse_answers_across_input_types(self) -> None:
        save_user_answer("[82% Match] Unknown question: Are you comfortable with night shifts?", "No")
        save_user_answer("Years of GraphQL experience?", "3 years")
        save_user_answer("Preferred clouds?", "AWS, GCP")

        loaded = load_saved_answers()
        self.assertIn("are you comfortable with night shifts", loaded)
        self.assertEqual(loaded["are you comfortable with night shifts"], "No")

        solver = QuestionnaireSolver()
        radio_q = QuestionItem(prompt="Are you comfortable with night shifts?", input_type="radio", options=["Yes", "No"])
        self.assertEqual(solver.solve(radio_q).answer, "No")
        self.assertEqual(solver.solve(radio_q).source, "saved")

        num_q = QuestionItem(prompt="Years of GraphQL experience?", input_type="number", options=[])
        self.assertEqual(solver.solve(num_q).answer, "3")

        cb_q = QuestionItem(prompt="Preferred clouds?", input_type="checkbox", options=["AWS", "Azure", "GCP"])
        self.assertEqual(solver.solve(cb_q).answer, "AWS, GCP")

        text_q = QuestionItem(prompt="Are you comfortable with night shifts?", input_type="text", options=[])
        self.assertEqual(solver.solve(text_q).answer, "No")

        with self.assertRaises(ValueError):
            save_user_answer("Some question?", "   ")
        with self.assertRaises(ValueError):
            save_user_answer("   ", "Yes")


class TestResumeProfileLinkAutofill(unittest.TestCase):
    def test_extract_profile_supplements_linkedin_and_github_urls(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            resume = Path(folder) / "resume.txt"
            resume.write_text(
                "Aarav Sharma\nSenior Software Engineer at Razorpay\n"
                "LinkedIn: linkedin.com/in/aarav-sharma\nGitHub: https://github.com/aaravsharma\n",
                encoding="utf-8",
            )
            fake_json = json.dumps(
                {
                    "search_queries": ["React Developer", "Frontend Engineer"],
                    "experience_years": 5,
                    "full_name": "Aarav Sharma",
                    "current_company": "Razorpay",
                    "current_title": "Senior Software Engineer",
                    "total_experience": "5 Years",
                    "current_location": "Bengaluru",
                    "work_authorization": "Indian Citizen",
                    "linkedin_url": "",
                    "github_url": "",
                    "skills": "React, TypeScript, Node.js",
                }
            )
            with (
                patch.object(questionnaire, "create_genai_client", return_value=MagicMock()),
                patch.object(questionnaire.GATE, "send", return_value=fake_json),
            ):
                data = questionnaire.extract_profile_and_keywords_from_resume(resume, "fake-key")

            self.assertEqual(data["current_company"], "Razorpay")
            self.assertEqual(data["current_title"], "Senior Software Engineer")
            self.assertEqual(data["work_authorization"], "Indian Citizen")
            self.assertEqual(data["linkedin_url"], "https://linkedin.com/in/aarav-sharma")
            self.assertEqual(data["github_url"], "https://github.com/aaravsharma")


class TestExclusionFiltersAndDismiss(unittest.TestCase):
    def test_settings_form_merges_exclusion_lists(self) -> None:
        base = config.get_default_user_config()
        view = settings_view(base)
        self.assertEqual(view["excluded_companies"], [])
        self.assertEqual(view["excluded_title_words"], [])

        updated = merge_settings(
            base,
            {
                "excluded_companies": ["Acme Staffing", "CurrentCo", "Acme Staffing", " "],
                "excluded_title_words": ["intern", "sales", ""],
            },
        )
        self.assertEqual(updated["excluded_companies"], ["Acme Staffing", "CurrentCo"])
        self.assertEqual(updated["excluded_title_words"], ["intern", "sales"])

    def test_runner_skips_excluded_company_and_title_before_opening_job(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            tracker = JobTracker(Path(folder) / "applied_jobs.json")
            jobs = [
                JobListing("1", "Senior React Developer", "Acme Staffing Pvt Ltd", "", "", "https://www.naukri.com/1", "React"),
                JobListing("2", "React Intern", "Razorpay", "", "", "https://www.naukri.com/2", "React"),
                JobListing("3", "Senior React Developer", "Zerodha", "", "", "https://www.naukri.com/3", "React"),
            ]
            fake_ctx = MagicMock()
            fake_ctx.__enter__.return_value = (None, MagicMock())
            fake_ctx.__exit__.return_value = False
            apply_mock = MagicMock(return_value=ApplyOutcome("applied", "ok"))
            automation = runner.AutomationRunner(tracker)
            with (
                patch.object(runner, "open_browser", return_value=fake_ctx),
                patch.object(runner, "verify_session", return_value=True),
                patch.object(runner, "refresh_profile", return_value=True),
                patch.object(runner, "collect_jobs", return_value=jobs),
                patch.object(runner, "safe_apply_to_job", apply_mock),
                patch.multiple(
                    config,
                    ENABLED_PORTALS=["naukri"],
                    SEARCH_QUERIES=["React"],
                    EXCLUDED_COMPANIES=["Acme Staffing"],
                    EXCLUDED_TITLE_WORDS=["intern"],
                    ENABLE_PROFILE_REFRESH=False,
                    RESUME_MATCH_FILTER_ENABLED=False,
                    MIN_DELAY_SECONDS=0.0,
                    MAX_DELAY_SECONDS=0.0,
                    GMAIL_ADDRESS="",
                ),
            ):
                automation.run_here(dry_run=False)

            self.assertIsNone(automation.error)
            self.assertEqual(apply_mock.call_count, 1)
            self.assertEqual(tracker.get_job("1")["status"], "skipped_filtered")
            self.assertEqual(tracker.get_job("2")["status"], "skipped_filtered")
            self.assertEqual(tracker.get_job("3")["status"], "applied")

    def test_tracker_dismiss_and_gui_api_save_question_answer(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            tracker_file = root / "applied_jobs.json"
            answers_file = root / "saved_answers.json"
            tracker = JobTracker(tracker_file)
            tracker.record_job(
                job_id="foundit:101",
                title="React Dev",
                company="Swiggy",
                url="https://www.foundit.in/job/react-101",
                query="React",
                status="skipped_unknown_question",
                reason="Unknown question: Are you willing to travel 50%?",
                platform="foundit",
            )
            self.assertFalse(job_view(tracker.get_job("foundit:101"))["dismissed"])
            tracker.set_dismissed("foundit:101", True)
            self.assertTrue(job_view(tracker.get_job("foundit:101"))["dismissed"])
            tracker.set_dismissed("foundit:101", False)
            self.assertFalse(job_view(tracker.get_job("foundit:101"))["dismissed"])

            # Verify Api.save_question_answer persists answer and dismisses the action item
            api = gui_app.Api.__new__(gui_app.Api)
            api._tracker = tracker
            with patch.object(config, "SAVED_ANSWERS_FILE", answers_file):
                reply = api.save_question_answer("Are you willing to travel 50%?", "No", "foundit:101")
                self.assertTrue(reply["ok"])
                self.assertEqual(load_saved_answers(answers_file)["are you willing to travel 50"], "No")
            self.assertTrue(tracker.get_job("foundit:101")["dismissed"])


class TestMultiPortalCliLogin(unittest.TestCase):
    def test_main_parses_portal_flag_and_invokes_interactive_login(self) -> None:
        args = cli_main.parse_args(["--login", "--portal", "foundit"])
        self.assertTrue(args.login)
        self.assertEqual(args.portal, "foundit")

        with (
            patch.object(cli_main, "run_interactive_login", return_value=True) as login_mock,
            patch.object(cli_main, "setup_logging"),
            patch.object(config, "ensure_runtime_dirs"),
            patch.object(config, "ENABLED_PORTALS", ["naukri", "foundit"]),
        ):
            self.assertEqual(cli_main.main(["--login", "--portal", "all"]), 0)
            self.assertEqual([call.args[0] for call in login_mock.call_args_list], ["naukri", "foundit"])

    def test_save_session_supports_non_naukri_portal(self) -> None:
        fake_proc = MagicMock()
        fake_ctx = MagicMock()
        fake_ctx.__enter__.return_value = (None, MagicMock())
        fake_ctx.__exit__.return_value = False
        fake_portal = MagicMock()
        fake_portal.capabilities.id = "foundit"
        fake_portal.capabilities.display_name = "Foundit"
        fake_portal.capabilities.login_url = "https://www.foundit.in/rio/login"
        fake_portal.verify_session.return_value = True

        with tempfile.TemporaryDirectory() as folder:
            tracker = JobTracker(Path(folder) / "applied_jobs.json")
            with (
                patch.object(save_session, "get_portal", return_value=fake_portal),
                patch.object(save_session, "launch_login_browser", return_value=fake_proc) as launch_mock,
                patch.object(save_session, "open_browser", return_value=fake_ctx),
                patch.object(save_session, "JobTracker", return_value=tracker),
            ):
                self.assertTrue(save_session.run_interactive_login("foundit"))
            launch_mock.assert_called_once_with(url="https://www.foundit.in/rio/login")
            self.assertTrue(tracker.get_session("foundit")["logged_in"])


class TestPerPortalRunAndTabIsolation(unittest.TestCase):
    def test_explicit_portals_arg_runs_only_selected_portal(self) -> None:
        from core.portals.registry import get_portal, register_portal
        from tests.test_portals import FakeSecondPortal

        original = get_portal("foundit")
        self.addCleanup(lambda: register_portal(original))
        fake_foundit = FakeSecondPortal(
            "foundit",
            jobs=[JobListing("777", "React Dev", "Swiggy", "", "", "https://www.foundit.in/777", "React", platform="foundit")],
        )
        register_portal(fake_foundit)

        with tempfile.TemporaryDirectory() as folder:
            tracker = JobTracker(Path(folder) / "applied_jobs.json")
            fake_ctx = MagicMock()
            fake_ctx.__enter__.return_value = (MagicMock(), MagicMock())
            fake_ctx.__exit__.return_value = False
            naukri_collect = MagicMock(return_value=[])
            automation = runner.AutomationRunner(tracker)
            with (
                patch.object(runner, "open_browser", return_value=fake_ctx),
                patch.object(runner, "collect_jobs", naukri_collect),
                patch.multiple(
                    config,
                    ENABLED_PORTALS=["naukri", "foundit"],
                    SEARCH_QUERIES=["React"],
                    ENABLE_PROFILE_REFRESH=False,
                    RESUME_MATCH_FILTER_ENABLED=False,
                    MIN_DELAY_SECONDS=0.0,
                    MAX_DELAY_SECONDS=0.0,
                    GMAIL_ADDRESS="",
                ),
            ):
                automation.run_here(dry_run=False, portals=["foundit"])

            self.assertIsNone(automation.error)
            naukri_collect.assert_not_called()
            self.assertEqual(tracker.get_job("foundit:777")["status"], "applied")

    def test_closing_tab_on_one_portal_continues_remaining_portals(self) -> None:
        from playwright.sync_api import Error as PlaywrightError

        from core.portals.registry import get_portal, register_portal
        from tests.test_portals import FakeSecondPortal

        original = get_portal("foundit")
        self.addCleanup(lambda: register_portal(original))
        broken_foundit = FakeSecondPortal("foundit", raise_on_collect=PlaywrightError("Target page closed"))
        register_portal(broken_foundit)

        with tempfile.TemporaryDirectory() as folder:
            tracker = JobTracker(Path(folder) / "applied_jobs.json")
            closed_page = MagicMock()
            closed_page.is_closed.return_value = True
            fresh_page = MagicMock()
            fresh_page.is_closed.return_value = False
            browser_context = MagicMock()
            browser_context.new_page.return_value = fresh_page
            fake_ctx = MagicMock()
            fake_ctx.__enter__.return_value = (browser_context, closed_page)
            fake_ctx.__exit__.return_value = False
            naukri_jobs = [JobListing("501", "React Dev", "Zerodha", "", "", "https://www.naukri.com/501", "React")]
            automation = runner.AutomationRunner(tracker)
            with (
                patch.object(runner, "open_browser", return_value=fake_ctx),
                patch.object(runner, "verify_session", return_value=True),
                patch.object(runner, "refresh_profile", return_value=True),
                patch.object(runner, "collect_jobs", return_value=naukri_jobs),
                patch.object(runner, "safe_apply_to_job", return_value=ApplyOutcome("applied", "ok")),
                patch.multiple(
                    config,
                    ENABLED_PORTALS=["foundit", "naukri"],
                    SEARCH_QUERIES=["React"],
                    ENABLE_PROFILE_REFRESH=False,
                    RESUME_MATCH_FILTER_ENABLED=False,
                    MIN_DELAY_SECONDS=0.0,
                    MAX_DELAY_SECONDS=0.0,
                    GMAIL_ADDRESS="",
                ),
            ):
                automation.run_here(dry_run=False)

            self.assertIsNone(automation.error)
            browser_context.new_page.assert_called_once()
            self.assertEqual(tracker.get_job("501")["status"], "applied")


class TestMultiProviderAiAndLocalMatch(unittest.TestCase):
    def test_gate_falls_back_to_backup_provider_on_gemini_daily_limit(self) -> None:
        from core.ai import Gate

        gate = Gate()
        client = MagicMock()
        client.models.generate_content.side_effect = RuntimeError(
            "429 RESOURCE_EXHAUSTED: GenerateRequestsPerDayPerProjectPerModel"
        )
        with (
            patch.multiple(
                config,
                AI_FALLBACK_PROVIDER="groq",
                AI_FALLBACK_API_KEY="test-backup-token",  # pragma: allowlist secret
                AI_FALLBACK_MODEL="llama-3.3-70b-versatile",
                AI_FALLBACK_BASE_URL="",
            ),
            patch("core.ai.send_openai_compatible", return_value="backup answer") as fallback_mock,
        ):
            result = gate.send(client, "Question?", "gemini-2.5-flash")

        self.assertEqual(result, "backup answer")
        fallback_mock.assert_called_once()
        self.assertIn("api.groq.com", fallback_mock.call_args.kwargs["base_url"])
        self.assertEqual(fallback_mock.call_args.kwargs["model"], "llama-3.3-70b-versatile")

    def test_gate_uses_ollama_directly_without_gemini_key(self) -> None:
        from core.ai import Gate, has_any_ai

        gate = Gate()
        with (
            patch.multiple(
                config,
                GEMINI_API_KEY="",
                AI_FALLBACK_PROVIDER="ollama",
                AI_FALLBACK_API_KEY="",
                AI_FALLBACK_MODEL="llama3.2",
                AI_FALLBACK_BASE_URL="http://localhost:11434/v1",
            ),
            patch("core.ai.send_openai_compatible", return_value="local ollama reply") as fallback_mock,
        ):
            self.assertTrue(has_any_ai())
            result = gate.send(None, "Hello local model", "gemini-2.5-flash")

        self.assertEqual(result, "local ollama reply")
        fallback_mock.assert_called_once_with(
            "Hello local model",
            base_url="http://localhost:11434/v1",
            api_key="",
            model="llama3.2",
        )

    def test_send_openai_compatible_parses_response_and_handles_429(self) -> None:
        import io
        import json
        import urllib.error

        from core.ai import AiLimitError, send_openai_compatible

        payload = json.dumps({"choices": [{"message": {"content": "  Yes, 3 years  "}}]}).encode("utf-8")
        fake_resp = MagicMock()
        fake_resp.read.return_value = payload
        fake_resp.__enter__.return_value = fake_resp
        fake_resp.__exit__.return_value = False

        with patch("core.ai.urllib.request.urlopen", return_value=fake_resp) as open_mock:
            text = send_openai_compatible(
                "Experience?",
                base_url="https://api.groq.com/openai/v1",
                api_key="test-token",  # pragma: allowlist secret
                model="llama-3.3-70b-versatile",
            )
        self.assertEqual(text, "Yes, 3 years")
        req = open_mock.call_args.args[0]
        self.assertEqual(req.full_url, "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(req.headers.get("Authorization"), "Bearer test-token")

        err = urllib.error.HTTPError(
            "https://api.groq.com/openai/v1/chat/completions",
            429,
            "Too Many Requests",
            hdrs=None,  # type: ignore[arg-type]
            fp=io.BytesIO(b'{"error":"rate limit"}'),
        )
        with patch("core.ai.urllib.request.urlopen", side_effect=err):
            with self.assertRaises(AiLimitError):
                send_openai_compatible(
                    "Experience?",
                    base_url="https://api.groq.com/openai/v1",
                    api_key="test-token",  # pragma: allowlist secret
                    model="llama-3.3-70b-versatile",
                )

    def test_resume_matcher_local_only_skips_ai_and_returns_final_scores(self) -> None:
        from core import resume_matcher

        job = JobListing("1", "Python Backend Engineer", "Acme", "", "", "https://example.com/1", "Python Django SQL")
        jobs = [(job, "Looking for a Python Backend Engineer skilled in Django, SQL, and REST APIs.")]
        with (
            patch.multiple(
                config,
                RESUME_MATCH_LOCAL_ONLY=True,
                GEMINI_API_KEY="some-key",  # pragma: allowlist secret
            ),
            patch.object(resume_matcher.GATE, "send") as gate_mock,
        ):
            key_local = resume_matcher.score_key("Python Django")
            scores = resume_matcher.score_jobs("Python Django SQL REST APIs", jobs)
            config.RESUME_MATCH_LOCAL_ONLY = False
            key_ai = resume_matcher.score_key("Python Django")

        gate_mock.assert_not_called()
        self.assertNotEqual(key_local, key_ai)
        self.assertEqual(len(scores), 1)
        self.assertTrue(scores[0].final)
        self.assertGreater(scores[0].score, 0)

    def test_fallback_api_key_never_leaks_to_user_config_or_settings_view(self) -> None:
        from core.settings_form import SettingsError, merge_settings, settings_view

        base = config.get_default_user_config()
        with self.assertRaises(SettingsError) as ctx:
            merge_settings(base, {"ai_fallback_provider": "unknown_vendor"})
        self.assertIn("ai_fallback_provider", ctx.exception.fields)

        merged = merge_settings(
            base,
            {
                "resume_match_local_only": True,
                "ai_fallback_provider": "groq",
                "ai_fallback_model": "llama-3.3-70b-versatile",
                "ai_fallback_api_key": "secret-backup-value",  # pragma: allowlist secret
            },
        )
        view = settings_view(merged)
        self.assertTrue(view["resume_match_local_only"])
        self.assertEqual(view["ai_fallback_provider"], "groq")
        self.assertTrue(view["secrets_saved"]["ai_fallback_api_key"])
        self.assertNotIn("secret-backup-value", str(view))

        with tempfile.TemporaryDirectory() as folder:
            cfg_path = Path(folder) / "user_config.json"
            with (
                patch.multiple(
                    config,
                    USER_CONFIG_FILE=cfg_path,
                    RESUME_MATCH_LOCAL_ONLY=config.RESUME_MATCH_LOCAL_ONLY,
                    AI_FALLBACK_PROVIDER=config.AI_FALLBACK_PROVIDER,
                    AI_FALLBACK_MODEL=config.AI_FALLBACK_MODEL,
                    AI_FALLBACK_BASE_URL=config.AI_FALLBACK_BASE_URL,
                    AI_FALLBACK_API_KEY=config.AI_FALLBACK_API_KEY,
                ),
                patch.object(config, "get_secret", return_value=""),
                patch.object(config, "set_secret", return_value=True),
            ):
                config.save_user_config(merged)
            saved_text = cfg_path.read_text(encoding="utf-8")
            self.assertNotIn("secret-backup-value", saved_text)
            self.assertNotIn("ai_fallback_api_key", saved_text)


if __name__ == "__main__":
    unittest.main()
