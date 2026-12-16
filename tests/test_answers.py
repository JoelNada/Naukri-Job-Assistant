"""What the AI may answer, how answers are typed in, and what is sent to the user afterwards."""

from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import config
from core import ai, notifier, profile_refresher, questionnaire, resume_matcher
from core.job_scraper import JobListing
from core.applier import _extract_current_drawer_question, _fill_drawer_answer
from core.questionnaire import QuestionItem, QuestionnaireSolver, extract_profile_and_keywords_from_resume, extract_resume_text
from core.profile_refresher import refresh_profile
from core.resume_matcher import MatchScore, extract_job_description_from_page, score_jobs
from tests.test_browser_flows import BrowserTestCase


class SimpleNamespace_error(Exception):
    """An error shaped like the Gemini library's, carrying an HTTP status code."""

    def __init__(self, code: int) -> None:
        super().__init__("request failed")
        self.code = code


def ai_replying(text: str | None = None, error: Exception | None = None) -> MagicMock:
    client = MagicMock()
    client.models.generate_content.side_effect = error
    client.models.generate_content.return_value = SimpleNamespace(text=text)
    return client


class TestAiAnswers(unittest.TestCase):
    def answer(self, reply: str, input_type: str = "text", options: list[str] | None = None, prompt: str = "Tell us about Python") -> str | None:
        with patch.object(questionnaire, "create_genai_client", return_value=ai_replying(reply)), patch.object(questionnaire, "_LEGACY_QA_RULES", []):
            return QuestionnaireSolver(gemini_api_key="test").solve(QuestionItem(prompt, input_type, options or [])).answer

    def test_numbers_are_sent_whole_or_not_at_all(self) -> None:
        cases = {"4": "4", "12,00,000": "1200000", "1,200,000": "1200000", "3.5 years": "3.5", "3-5": None, "2 or 3": None, "a few": None}
        for reply, expected in cases.items():
            with self.subTest(reply):
                self.assertEqual(self.answer(reply, "number"), expected)

    def test_unknown_or_unlisted_answers_are_not_sent(self) -> None:
        self.assertIsNone(self.answer("UNKNOWN"))
        self.assertIsNone(self.answer(""))
        self.assertIsNone(self.answer("Maybe", "radio", ["Yes", "No"]))
        self.assertEqual(self.answer('"Yes"', "radio", ["Yes", "No"]), "Yes")

    def test_every_ticked_option_must_exist(self) -> None:
        self.assertEqual(self.answer("Python, Java", "checkbox", ["Python", "Java", "Go"]), "Python, Java")
        self.assertIsNone(self.answer("Python, Rust", "checkbox", ["Python", "Java", "Go"]))

    def test_the_ai_sees_only_confirmed_facts_and_is_told_not_to_invent(self) -> None:
        client = ai_replying("Yes")
        with patch.object(questionnaire, "create_genai_client", return_value=client), patch.object(config, "CANDIDATE_PROFILE", {"skills": "Python"}):
            QuestionnaireSolver(gemini_api_key="test").solve(QuestionItem("Do you know Python?"))
        prompt = client.models.generate_content.call_args.kwargs["contents"]
        self.assertIn("Key Skills: Python", prompt)
        self.assertNotIn("CTC:", prompt)
        self.assertIn("Never invent", prompt)

    def test_a_failing_ai_leaves_the_question_unanswered(self) -> None:
        with patch.object(questionnaire, "create_genai_client", return_value=ai_replying(error=RuntimeError("server error"))), patch.object(questionnaire, "_LEGACY_QA_RULES", []):
            self.assertIsNone(QuestionnaireSolver(gemini_api_key="test").solve(QuestionItem("Do you know Python?")).answer)

    def test_a_used_up_key_is_reported_and_not_called_again(self) -> None:
        for error in (RuntimeError("429 RESOURCE_EXHAUSTED"), RuntimeError("You exceeded your current quota"), SimpleNamespace_error(429)):
            with self.subTest(str(error)):
                client = ai_replying(error=error)
                with patch.object(questionnaire, "create_genai_client", return_value=client), patch.object(questionnaire, "_LEGACY_QA_RULES", []):
                    solver = QuestionnaireSolver(gemini_api_key="test")
                    with self.assertRaises(questionnaire.AiLimitError):
                        solver.solve(QuestionItem("Do you know Python?"))
                    with self.assertRaises(questionnaire.AiLimitError):
                        solver.solve(QuestionItem("Do you know Java?"))
                # Asked again after each wait, then never again in this run.
                self.assertEqual(client.models.generate_content.call_count, 1 + len(ai.LIMIT_WAITS))


class TestGeminiLimits(unittest.TestCase):
    """The error texts are shaped like Gemini's own. Every limit is worded the same; only the details differ."""

    START = "429 RESOURCE_EXHAUSTED. You exceeded your current quota, please check your plan and billing details. "

    def setUp(self) -> None:
        ai.GATE.reset()
        self.addCleanup(ai.GATE.reset)

    def limit(self, details: str) -> SimpleNamespace_error:
        error = SimpleNamespace_error(429)
        error.args = (self.START + details,)
        return error

    def test_only_a_short_limit_is_waited_for(self) -> None:
        per_minute = "'quotaId': 'GenerateRequestsPerMinutePerProjectPerModel-FreeTier', 'quotaValue': '10'"
        with patch.object(ai, "LIMIT_WAITS", (15.0, 30.0, 60.0)):
            self.assertEqual(ai.wait_for_limit(self.limit(per_minute + " Please retry in 21.5s."), 0), 22.5)
            self.assertEqual(ai.wait_for_limit(self.limit(per_minute + ", 'retryDelay': '40s'"), 0), 41)
            self.assertEqual([ai.wait_for_limit(self.limit(per_minute), n) for n in range(4)], [15, 30, 60, None])
            for used_up in ("'quotaId': 'GenerateRequestsPerDayPerProjectPerModel-FreeTier'", "limit: 0", "Please retry in 3600s."):
                self.assertIsNone(ai.wait_for_limit(self.limit(used_up), 0), used_up)

    def test_a_per_minute_limit_does_not_end_ai_for_the_run(self) -> None:
        waits: list[float] = []
        client = ai_replying()
        client.models.generate_content.side_effect = [self.limit("RequestsPerMinute"), SimpleNamespace(text="Yes"), SimpleNamespace(text="No")]
        with patch.object(ai.GATE, "on_wait", waits.append), patch.object(questionnaire, "create_genai_client", return_value=client), patch.object(questionnaire, "_LEGACY_QA_RULES", []):
            solver = QuestionnaireSolver(gemini_api_key="test")
            self.assertEqual(solver.solve(QuestionItem("Do you know Python?")).answer, "Yes")
            self.assertEqual(solver.solve(QuestionItem("Do you know Java?")).answer, "No")
        self.assertEqual(len(waits), 1)

    def test_a_daily_limit_is_asked_only_once(self) -> None:
        client = ai_replying(error=self.limit("'quotaId': 'GenerateRequestsPerDayPerProjectPerModel-FreeTier'"))
        with self.assertRaises(ai.AiLimitError):
            ai.GATE.send(client, "Hi")
        self.assertEqual(client.models.generate_content.call_count, 1)

    def test_later_requests_keep_to_the_pace_gemini_allows(self) -> None:
        client = ai_replying()
        error = self.limit("'quotaId': 'GenerateRequestsPerMinutePerProjectPerModel-FreeTier', 'quotaValue': '10'")
        client.models.generate_content.side_effect = [error, *[SimpleNamespace(text="ok")] * 2]
        with patch.object(ai, "pause") as pause:
            ai.GATE.send(client, "Hi")
            ai.GATE.send(client, "Hi")
        # No time passes while pause is replaced, so the second request is two six-second steps away.
        self.assertEqual([round(call.args[0]) for call in pause.call_args_list if call.args[0] > 1], [6, 12])

    def test_a_busy_server_is_asked_once_more(self) -> None:
        client = ai_replying()
        client.models.generate_content.side_effect = [SimpleNamespace_error(503), SimpleNamespace(text="ok")]
        self.assertEqual(ai.GATE.send(client, "Hi"), "ok")
        client = ai_replying(error=SimpleNamespace_error(503))
        with self.assertRaises(SimpleNamespace_error):
            ai.GATE.send(client, "Hi")
        self.assertEqual(client.models.generate_content.call_count, 2)

    def test_the_same_question_is_asked_once_per_run(self) -> None:
        client = ai_replying("Yes")
        with patch.object(questionnaire, "create_genai_client", return_value=client), patch.object(questionnaire, "_LEGACY_QA_RULES", []):
            solver = QuestionnaireSolver(gemini_api_key="test")
            for _ in range(3):
                self.assertEqual(solver.solve(QuestionItem("Do you know Python?")).answer, "Yes")
        self.assertEqual(client.models.generate_content.call_count, 1)


class TestResume(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_reading_each_kind_of_file(self) -> None:
        text = self.folder / "cv.txt"
        text.write_text("Python developer", encoding="utf-8")
        word = self.folder / "cv.docx"
        with zipfile.ZipFile(word, "w") as archive:
            archive.writestr("word/document.xml", '<w:d xmlns:w="urn:w"><w:t>Python</w:t><w:t>developer</w:t></w:d>')
        broken = self.folder / "cv.pdf"
        broken.write_bytes(b"not a pdf")
        self.assertEqual(extract_resume_text(text), "Python developer")
        self.assertEqual(extract_resume_text(word), "Python developer")
        self.assertEqual(extract_resume_text(broken), "")
        self.assertEqual(extract_resume_text(None), "")

    def test_docx_preserves_split_runs_headers_footers_and_tables(self) -> None:
        word = self.folder / "structured.docx"
        with zipfile.ZipFile(word, "w") as archive:
            archive.writestr(
                "word/header1.xml",
                '<w:hdr xmlns:w="urn:w"><w:p><w:r><w:t>Senior Full-Stack Engineer</w:t></w:r></w:p></w:hdr>',
            )
            archive.writestr(
                "word/document.xml",
                '<w:document xmlns:w="urn:w"><w:body>'
                '<w:p><w:r><w:t>Java</w:t></w:r><w:r><w:t>Script</w:t></w:r>'
                '<w:r><w:t xml:space="preserve"> and </w:t></w:r>'
                '<w:r><w:t>Node</w:t></w:r><w:r><w:t>.js</w:t></w:r></w:p>'
                '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Backend</w:t></w:r></w:p></w:tc>'
                '<w:tc><w:p><w:r><w:t>PostgreSQL</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
                '<w:p><w:r><w:t>Line1</w:t><w:br/><w:t>Line2</w:t></w:r></w:p>'
                '</w:body></w:document>',
            )
            archive.writestr(
                "word/footer1.xml",
                '<w:ftr xmlns:w="urn:w"><w:p><w:r><w:t>Kubernetes Certified</w:t></w:r></w:p></w:ftr>',
            )
        extracted = extract_resume_text(word)
        self.assertIn("Senior Full-Stack Engineer", extracted)
        self.assertIn("JavaScript and Node.js", extracted)
        self.assertIn("Backend", extracted)
        self.assertIn("PostgreSQL", extracted)
        self.assertIn("Line1\nLine2", extracted)
        self.assertIn("Kubernetes Certified", extracted)

    def test_scanned_pdf_fallback_and_match_context_merge(self) -> None:
        pdf = self.folder / "scanned.pdf"
        pdf.write_bytes(b"%PDF-1.4 scanned image")
        client = ai_replying("Jane Doe\nPython FastAPI Docker")
        with patch.object(questionnaire, "create_genai_client", return_value=client):
            found = questionnaire.extract_resume_text_via_gemini(pdf, "key")
        self.assertEqual(found, "Jane Doe\nPython FastAPI Docker")
        call_cfg = client.models.generate_content.call_args.kwargs.get("config")
        self.assertIsNotNone(call_cfg)
        self.assertEqual(call_cfg.temperature, 0.0)
        self.assertEqual(questionnaire.extract_resume_text_via_gemini(pdf, ""), "")
        self.assertEqual(questionnaire.extract_resume_text_via_gemini(self.folder / "missing.pdf", "key"), "")

        with patch.object(config, "CANDIDATE_PROFILE", {"skills": "Kubernetes, AWS", "total_experience": "5 Years"}):
            merged = questionnaire.build_match_resume_text("Python Developer")
        self.assertIn("Python Developer", merged)
        self.assertIn("Additional Profile Skills: Kubernetes, AWS", merged)
        self.assertIn("Total Experience: 5 Years", merged)
        with patch.object(config, "CANDIDATE_PROFILE", {}):
            self.assertEqual(questionnaire.build_match_resume_text("Python Developer"), "Python Developer")

    def test_filling_the_profile_from_a_resume(self) -> None:
        resume = self.folder / "cv.txt"
        resume.write_text("Python developer", encoding="utf-8")
        with patch.object(questionnaire, "create_genai_client", return_value=ai_replying('```json\n{"skills": "Python"}\n```')):
            self.assertEqual(extract_profile_and_keywords_from_resume(resume, "key"), {"skills": "Python"})
        with patch.object(questionnaire, "create_genai_client", return_value=ai_replying("[]")), self.assertRaises(ValueError):
            extract_profile_and_keywords_from_resume(resume, "key")
        for path, key in ((resume, " "), (self.folder / "missing.txt", "key")):
            with self.assertRaises(ValueError):
                extract_profile_and_keywords_from_resume(path, key)


class TestMatchScore(unittest.TestCase):
    def score(self, client: MagicMock, jobs: int = 1) -> list[MatchScore]:
        listed = [(JobListing(str(n), "Python Developer", "Acme", "", "", "", "q"), "Python and Django") for n in range(jobs)]
        with patch.object(resume_matcher, "create_genai_client", return_value=client):
            return score_jobs("Python Django", listed, "key")

    def test_ai_score_is_kept_within_bounds(self) -> None:
        reply = json.dumps([{"job": 1, "score": 250, "reason": "Great"}])
        self.assertEqual(self.score(ai_replying(reply)), [MatchScore(100, "Great")])

    def test_rubric_breakdown_is_summed_clamped_and_uses_deterministic_json_config(self) -> None:
        reply = json.dumps(
            [
                {
                    "job": 1,
                    "skills_score": 44,
                    "experience_score": 20,
                    "preferred_score": 11,
                    "practical_score": 9,
                    "score": 99,
                    "reason": "Strong Python/Django match; missing K8s",
                }
            ]
        )
        client = ai_replying(reply)
        self.assertEqual(self.score(client), [MatchScore(84, "Strong Python/Django match; missing K8s")])
        call_kwargs = client.models.generate_content.call_args.kwargs
        self.assertIn("skills_score (0-50)", call_kwargs["contents"])
        self.assertEqual(call_kwargs["config"].temperature, 0.0)
        self.assertEqual(call_kwargs["config"].response_mime_type, "application/json")

    def test_rubric_caps_components_rejects_booleans_and_parses_with_trailing_brackets(self) -> None:
        reply = (
            'Here is the result:\n```json\n'
            '[{"job": 1, "skills_score": 80, "experience_score": 30, "preferred_score": 20, "practical_score": 15, "score": 100, "reason": "Capped"}, '
            '{"job": 2, "score": true, "reason": "Bool ignored"}]\n'
            '```\nNote: evaluated [independently].'
        )
        scores = self.score(ai_replying(reply), 2)
        self.assertEqual(scores[0], MatchScore(100, "Capped"))
        self.assertFalse(scores[1].final)

    def test_score_key_tracks_model_changes(self) -> None:
        with patch.multiple(config, GEMINI_API_KEY="k", GEMINI_MODEL="gemini-3.8-flash"):  # pragma: allowlist secret
            key_a = resume_matcher.score_key("Python developer")
        with patch.multiple(config, GEMINI_API_KEY="k", GEMINI_MODEL="gemini-4-hydrogen"):  # pragma: allowlist secret
            key_b = resume_matcher.score_key("Python developer")
        with patch.multiple(config, GEMINI_API_KEY=""):
            key_words = resume_matcher.score_key("Python developer")
        self.assertNotEqual(key_a, key_b)
        self.assertNotEqual(key_a, key_words)

    def test_several_jobs_share_one_request(self) -> None:
        client = ai_replying(json.dumps([{"job": n, "score": n * 10, "reason": "ok"} for n in (3, 1, 2)]))
        self.assertEqual([s.score for s in self.score(client, 3)], [10, 20, 30])
        self.assertEqual(client.models.generate_content.call_count, 1)

    def test_a_job_the_ai_left_out_or_repeated_is_compared_by_words(self) -> None:
        reply = json.dumps([{"job": 1, "score": 90}, {"job": 2, "score": 90}, {"job": 2, "score": 10}, {"job": 9, "score": 90}, "x"])
        scores = self.score(ai_replying(reply), 3)
        self.assertEqual([s.final for s in scores], [True, False, False])

    def test_words_are_compared_when_the_ai_fails(self) -> None:
        for client in (ai_replying(error=RuntimeError("server error")), ai_replying("no score here")):
            [score] = self.score(client)
            self.assertIn("Keyword overlap", score.reason)
            self.assertFalse(score.final, "a rough score must not be remembered")

    def test_a_used_up_key_is_not_scored_by_keywords(self) -> None:
        # A keyword score could skip a good job as a low match only because the AI was unavailable.
        with self.assertRaises(questionnaire.AiLimitError):
            self.score(ai_replying(error=RuntimeError("429 Too Many Requests")))

    def test_nothing_to_compare(self) -> None:
        for resume, title in ((" ", "Dev"), ("Python", "")):
            [score] = score_jobs(resume, [(JobListing("1", title, "Acme", "", "", "", "q"), "")], "")
            self.assertEqual(score.score, 0)


class TestFilling(BrowserTestCase):
    def fill(self, field: str, answer: str) -> tuple[str, bool]:
        self.page.set_content(f'<div id="d"><p class="msg">Your question here</p>{field}</div>')
        drawer = self.page.locator("#d")
        question, target = _extract_current_drawer_question(drawer)
        assert question and target
        return question.input_type, _fill_drawer_answer(drawer, question, target, answer)

    def test_each_kind_of_field(self) -> None:
        cases = [
            ("<textarea id=f></textarea>", "textarea"),
            ("<input id=f type=text>", "text"),
            ("<input id=f type=number>", "number"),
            ("<select id=f><option>Select one</option><option>7</option></select>", "select"),
        ]
        for field, kind in cases:
            with self.subTest(kind):
                self.assertEqual(self.fill(field, "7"), (kind, True))
                self.assertEqual(self.page.locator("#f").input_value(), "7")
        self.assertEqual(self.fill("<div id=f contenteditable=true></div>", "Hello"), ("text", True))
        self.assertEqual(self.page.locator("#f").inner_text(), "Hello")

    def test_checkboxes(self) -> None:
        boxes = "<label><input type=checkbox id=p>Python</label><input type=checkbox id=j><label>Java</label>"
        self.assertEqual(self.fill(boxes, "Python; Java"), ("checkbox", True))
        self.assertTrue(self.page.locator("#p").is_checked())

    def test_resume_upload(self) -> None:
        field = "<input type=file id=f>"
        with tempfile.TemporaryDirectory() as folder, patch.object(config, "RESUME_PATH", Path(folder) / "cv.txt"):
            self.assertEqual(self.fill(field, ""), ("file", False))
            config.RESUME_PATH.write_text("cv", encoding="utf-8")
            self.assertEqual(self.fill(field, ""), ("file", True))
            self.assertEqual(self.page.evaluate("document.getElementById('f').files[0].name"), "cv.txt")
            self.fill(field + "<button onclick=\"this.dataset.hit=1\">I'll do it later</button>", "")
            self.assertEqual(self.page.locator("button").get_attribute("data-hit"), "1")

    def test_no_question(self) -> None:
        self.page.set_content('<div id="d"><p class="msg">Yes</p></div>')
        self.assertEqual(_extract_current_drawer_question(self.page.locator("#d")), (None, None))

    def test_job_description_with_key_skills(self) -> None:
        text = "We build things. " * 10
        self.page.set_content(f'<div class="key-skill"><a>Python</a><a>SQL</a></div><div class="job-desc">{text}</div>')
        found = extract_job_description_from_page(self.page)
        self.assertTrue(found.startswith("Key Skills: Python, SQL\nWe build"), found)


class TestProfileRefresh(BrowserTestCase):
    def refresh(self, headline: str, dry_run: bool = False, closes: str = "true") -> bool:
        self.serve(
            '<div class="resumeHeadline"><span class="edit" onclick="document.getElementById(\'e\').hidden=false">edit</span></div>'
            f'<div id="e" class="resumeHeadlineEdit" hidden><textarea>{headline}</textarea>'
            f"<button onclick=\"window.saved=document.querySelector('textarea').value;document.getElementById('e').hidden={closes}\">Save</button></div>"
        )
        return refresh_profile(self.page, dry_run=dry_run)

    def test_only_a_full_stop_changes(self) -> None:
        for before, after in (("Python developer", "Python developer."), ("Python developer.", "Python developer")):
            self.assertTrue(self.refresh(before))
            self.assertEqual(self.page.evaluate("window.saved"), after)

    def test_nothing_is_saved_in_a_dry_run_or_without_a_headline(self) -> None:
        self.assertTrue(self.refresh("Python developer", dry_run=True))
        self.assertIsNone(self.page.evaluate("window.saved ?? null"))
        self.assertFalse(self.refresh(""))
        self.assertIsNone(self.page.evaluate("window.saved ?? null"))

    def test_a_save_naukri_did_not_accept_is_a_failure(self) -> None:
        with patch.object(profile_refresher, "SAVE_TIMEOUT_MS", 300):
            self.assertFalse(self.refresh("Python developer", closes="false"))

    def test_changed_page(self) -> None:
        self.serve("<p>New design</p>")
        self.assertFalse(refresh_profile(self.page))


class TestNotifications(unittest.TestCase):
    def test_a_failure_is_logged_without_the_token(self) -> None:
        with (
            patch.multiple(config, SMTP_USER="", TELEGRAM_BOT_TOKEN="bot-token", TELEGRAM_CHAT_ID="1"),
            patch.object(notifier.requests, "post", side_effect=RuntimeError("https://api.telegram.org/botbot-token/")),
            self.assertLogs("core.notifier", "WARNING") as logs,
        ):
            notifier.send_summary_notification("Subject", "Body")
        self.assertNotIn("bot-token", "".join(logs.output))

    def test_job_names_cannot_add_html_to_the_email(self) -> None:
        plain, html = notifier.build_skipped_external_sections([("<b>Dev</b>", "Acme", 'https://x.example/"onclick=')])
        self.assertIn("<b>Dev</b> @ Acme", plain)
        self.assertNotIn("<b>Dev</b>", html)
        self.assertNotIn('/"onclick', html)
        self.assertEqual(notifier.build_skipped_external_sections([]), ("", ""))


if __name__ == "__main__":
    unittest.main()
