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
from core import notifier, questionnaire, resume_matcher
from core.applier import _extract_current_drawer_question, _fill_drawer_answer
from core.questionnaire import QuestionItem, QuestionnaireSolver, extract_profile_and_keywords_from_resume, extract_resume_text
from core.profile_refresher import refresh_profile
from core.resume_matcher import extract_job_description_from_page, score_resume_job_match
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
    def score(self, client: MagicMock) -> tuple[int, str]:
        with patch.object(resume_matcher, "create_genai_client", return_value=client):
            return score_resume_job_match("Python Django", "Python Developer", "Acme", "Python and Django", "key")

    def test_ai_score_is_kept_within_bounds(self) -> None:
        self.assertEqual(self.score(ai_replying(json.dumps({"score": 250, "reason": "Great"}))), (100, "Great"))

    def test_words_are_compared_when_the_ai_fails(self) -> None:
        for client in (ai_replying(error=RuntimeError("server error")), ai_replying("no score here")):
            self.assertIn("Keyword overlap", self.score(client)[1])

    def test_a_used_up_key_is_not_scored_by_keywords(self) -> None:
        # A keyword score could skip a good job as a low match only because the AI was unavailable.
        with self.assertRaises(questionnaire.AiLimitError):
            self.score(ai_replying(error=RuntimeError("429 Too Many Requests")))

    def test_nothing_to_compare(self) -> None:
        self.assertEqual(score_resume_job_match(" ", "Dev", "Acme", "text")[0], 0)
        self.assertEqual(score_resume_job_match("Python", "", "Acme", "")[0], 0)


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
    def refresh(self, headline: str, dry_run: bool = False) -> bool:
        self.serve(
            '<div class="resumeHeadline"><span class="edit" onclick="document.getElementById(\'e\').hidden=false">edit</span></div>'
            f'<div id="e" class="resumeHeadlineEdit" hidden><textarea>{headline}</textarea>'
            "<button onclick=\"window.saved=document.querySelector('textarea').value\">Save</button></div>"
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

    def test_changed_page(self) -> None:
        self.serve("<p>New design</p>")
        self.assertFalse(refresh_profile(self.page))


class TestNotifications(unittest.TestCase):
    def test_a_failure_is_logged_without_the_token(self) -> None:
        with (
            patch.multiple(config, GMAIL_ADDRESS="", TELEGRAM_BOT_TOKEN="bot-token", TELEGRAM_CHAT_ID="1"),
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
