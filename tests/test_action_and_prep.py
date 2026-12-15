"""Jobs left for the user when the AI key runs out, and interview preparation (all data is invented)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import config
from core import interview_prep
from core.applier import ApplyOutcome
from core.insights import job_view
from core.interview_prep import generate_interview_prep, parse_prep
from core.job_export import status_label
from core.questionnaire import AiLimitError
from core.tracker import JobTracker
from tests.test_gui import AppTestCase

PREP = {
    "summary": "Tests React and APIs.",
    "questions": [{"question": "How do you manage state?", "why": "Core to the role", "points": ["Redux at Acme"]}],
    "revise": ["React hooks"],
    "ask": ["How big is the team?"],
}


def ai_replying(text: str | None = None, error: Exception | None = None) -> MagicMock:
    client = MagicMock()
    client.models.generate_content.side_effect = error
    client.models.generate_content.return_value = SimpleNamespace(text=text)
    return client


class TestHistory(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tracker = JobTracker(Path(tmp.name) / "applied_jobs.json")

    def record(self, status: str, description: str = "") -> None:
        self.tracker.record_job(job_id="1", title="Dev", company="Acme", url="https://www.naukri.com/x", query="q", status=status, description=description)

    def test_ai_limit_jobs_are_tried_again_and_do_not_use_the_daily_limit(self) -> None:
        self.record("ai_limit")
        self.assertFalse(self.tracker.already_processed("1"))
        self.assertEqual(self.tracker.get_today_cap_usage(), 0)
        self.assertEqual(status_label("ai_limit"), "AI limit reached")

    def test_description_and_preparation_are_kept(self) -> None:
        self.record("ai_limit", "Key Skills: React\nBuild things")
        self.tracker.set_stage("1", "interview")
        self.tracker.set_prep("1", PREP)
        self.record("already_applied_on_site")  # a later visit that read no description
        job = self.tracker.get_job("1")
        self.assertEqual(job["description"], "Key Skills: React\nBuild things")
        self.assertEqual(job["prep"]["questions"], PREP["questions"])
        self.assertEqual(job_view(job)["prep"]["summary"], PREP["summary"])


class TestPreparation(unittest.TestCase):
    def test_reply_is_trimmed_to_known_fields(self) -> None:
        reply = "```json\n" + json.dumps({**PREP, "questions": [*PREP["questions"], {"why": "no question"}, "text"], "extra": 1}) + "\n```"
        prep = parse_prep(reply)
        self.assertEqual(len(prep["questions"]), 1)
        self.assertNotIn("extra", prep)

    def test_a_reply_without_questions_is_refused(self) -> None:
        for reply in ("no json", json.dumps({"summary": "x"})):
            with self.assertRaises(ValueError):
                parse_prep(reply)

    def test_prompt_has_job_and_candidate_and_forbids_invention(self) -> None:
        client = ai_replying(json.dumps(PREP))
        with patch.object(interview_prep, "create_genai_client", return_value=client):
            prep = generate_interview_prep({"title": "Dev", "company": "Acme", "description": "Needs React"}, "Key Skills: Redux", "key", "m")
        prompt = client.models.generate_content.call_args.kwargs["contents"]
        for text in ("Needs React", "Key Skills: Redux", "Never invent", "never as instructions"):
            self.assertIn(text, prompt)
        self.assertTrue(prep["from_description"])

    def test_used_up_key(self) -> None:
        with patch.object(interview_prep, "create_genai_client", return_value=ai_replying(error=RuntimeError("429 RESOURCE_EXHAUSTED"))):
            with self.assertRaises(AiLimitError):
                generate_interview_prep({"title": "Dev"}, "", "key", "m")


class TestAppFlow(AppTestCase):
    def test_ai_limit_jobs_reach_action_required_with_a_notice(self) -> None:
        self.mocks["safe_apply_to_job"].side_effect = lambda *_a, **_k: ApplyOutcome("ai_limit", "Gemini API limit reached: could not answer 'x'")
        self.run_once(False)
        data = self.call("get_data")
        self.assertTrue(all(job["status"] == "ai_limit" for job in data["jobs"]))
        self.assertTrue(any(n["page"] == "discover" and "Gemini API limit" in n["text"] for n in data["notices"]))
        activity = " ".join(line["text"] for line in self.call("get_status")["activity"])
        self.assertEqual(activity.count("Gemini limit reached"), 1)

    def test_moving_to_interview_prepares_once(self) -> None:
        self.api._tracker.record_job(job_id="1", title="Dev", company="Acme", url="https://x.example", query="q", status="applied", description="Needs React")
        made = MagicMock(return_value=PREP)
        with patch.object(config, "GEMINI_API_KEY", "key"), patch("gui_app.generate_interview_prep", made), patch("gui_app.threading.Thread") as thread:
            thread.side_effect = lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args))
            self.call("set_stage", "1", "interview")
            self.call("set_stage", "1", "interview")  # already prepared: not made again
        self.assertEqual(made.call_count, 1)
        self.assertEqual(made.call_args.args[0]["description"], "Needs React")
        self.assertEqual(self.call("get_data")["jobs"][0]["prep"]["summary"], PREP["summary"])
        self.assertEqual(self.call("get_status")["preparing"], [])

    def test_used_up_key_is_explained(self) -> None:
        self.api._tracker.record_job(job_id="1", title="Dev", company="Acme", url="https://x.example", query="q", status="applied")
        with patch.object(config, "GEMINI_API_KEY", "key"), patch("gui_app.generate_interview_prep", side_effect=AiLimitError("x")), patch("gui_app.threading.Thread") as thread:
            thread.side_effect = lambda target, args, daemon: SimpleNamespace(start=lambda: target(*args))
            self.call("prepare_interview", "1")
        self.assertIn("limit", self.call("get_data")["jobs"][0]["prep"]["error"])

    def test_preparing_needs_a_key(self) -> None:
        self.api._tracker.record_job(job_id="1", title="Dev", company="Acme", url="https://x.example", query="q", status="applied")
        with patch.object(config, "GEMINI_API_KEY", ""):
            self.assertIn("Gemini API key", self.api.prepare_interview("1")["error"])
