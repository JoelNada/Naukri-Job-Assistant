"""Unit tests for questionnaire solver, job tracker, scraper helpers, and applier."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from core.applier import apply_to_job
from core.job_scraper import (
    JobListing,
    build_search_url,
    extract_job_id_from_url,
    is_external_apply_label,
)
from core.questionnaire import QuestionItem, QuestionnaireSolver
from core.tracker import JobTracker


class TestJobScraperHelpers(unittest.TestCase):
    def test_build_search_url_first_and_next_pages(self) -> None:
        url1 = build_search_url("React Developer", ["Hyderabad"], experience=4, freshness_days=7, page_num=1)
        self.assertIn("https://www.naukri.com/react-developer-jobs-in-hyderabad?", url1)
        self.assertIn("k=React+Developer", url1)
        self.assertIn("l=Hyderabad", url1)
        self.assertIn("experience=4", url1)
        self.assertIn("jobAge=7", url1)

        url2 = build_search_url("React Developer", ["Hyderabad"], experience=4, freshness_days=7, page_num=2)
        self.assertIn("/react-developer-jobs-in-hyderabad-2?", url2)

    def test_extract_job_id_from_url(self) -> None:
        url = "https://www.naukri.com/job-listings-react-developer-cognizant-hyderabad-3-to-6-years-281126001234?src=jobsearchDesk"
        self.assertEqual(extract_job_id_from_url(url), "281126001234")

    def test_is_external_apply_label(self) -> None:
        self.assertTrue(is_external_apply_label("Apply on company site"))
        self.assertTrue(is_external_apply_label("  Company Site "))
        self.assertFalse(is_external_apply_label("Apply"))
        self.assertFalse(is_external_apply_label("Quick Apply"))


class TestQuestionnaireSolver(unittest.TestCase):
    def setUp(self) -> None:
        self.solver = QuestionnaireSolver(gemini_api_key="")

    def test_all_categories_match(self) -> None:
        cases = [
            (QuestionItem("What is your official notice period?", "text"), "90 Days"),
            (QuestionItem("Are you currently serving your notice period?", "radio", ["Yes", "No"]), "No"),
            (QuestionItem("If negotiable, what is the earliest you can join?", "select", ["15 Days", "30 Days", "60 Days"]), "30 Days"),
            (QuestionItem("Current Annual CTC", "number"), "5"),
            (QuestionItem("Expected Annual CTC", "text"), "12-15 LPA"),
            (QuestionItem("Holding any offers?", "radio", ["Yes", "No"]), "No"),
            (QuestionItem("Total Work Experience (in years)", "number"), "4"),
            (QuestionItem("Current Employer", "text"), "Cognizant"),
            (QuestionItem("Current Location", "text"), "Hyderabad"),
            (QuestionItem("Comfortable with Rotational / Night Shifts?", "radio", ["Yes", "No"]), "No"),
            (QuestionItem("Highest Qualification", "select", ["Bachelor's Degree", "Master's Degree"]), "Bachelor's Degree"),
            (QuestionItem("Graduation Year", "number"), "2022"),
            (QuestionItem("Worked with Hiring Company Previously?", "radio", ["Yes", "No"]), "No"),
            (QuestionItem("Valid Indian Passport?", "radio", ["Yes", "No"]), "Yes"),
            (QuestionItem("How many years of experience do you have in React?", "number"), "4"),
            (QuestionItem("Rate yourself in Spring Boot on a scale of 1-5", "number"), "4"),
            (QuestionItem("Tell us about yourself", "textarea"), "Cognizant"),
            (QuestionItem("Please upload your resume", "file"), "resume.pdf"),
            (QuestionItem("Attach Resume / CV", "text"), "resume.pdf"),
            (QuestionItem("Full Name", "text"), "Joel Nada"),
            (QuestionItem("Email ID", "text"), "joelnada789@gmail.com"),
            (QuestionItem("Contact Number", "number"), "7032023213"),
            (QuestionItem("College Name", "text"), "Prasad V Potluri"),
        ]
        for question, expected_substr in cases:
            res = self.solver.solve(question)
            self.assertIsNotNone(res.answer, f"Failed to resolve: {question.prompt}")
            self.assertIn(expected_substr, res.answer)

    def test_fuzzy_matching_phrasing_variations(self) -> None:
        res = self.solver.solve(QuestionItem("Are you willing to relocate to another city?", "radio", ["Yes", "No"]))
        self.assertEqual(res.answer, "Yes")
        self.assertIn(res.source, ("exact", "fuzzy"))

    def test_safe_skip_unknown_question_without_llm(self) -> None:
        res = self.solver.solve(QuestionItem("What is your favorite astronomical constellation?", "text"))
        self.assertIsNone(res.answer)
        self.assertEqual(res.source, "unknown")


class TestJobTracker(unittest.TestCase):
    def test_dedup_quota_and_daily_run_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tracker_path = Path(tmpdir) / "applied_jobs.json"
            tracker = JobTracker(tracker_path)

            self.assertFalse(tracker.has_completed_run_today())
            self.assertEqual(tracker.remaining_daily_quota(35), 35)

            tracker.record_job(
                job_id="1001",
                title="React Dev",
                company="Acme",
                url="https://www.naukri.com/job-1001",
                query="React Developer",
                status="dry_run",
                reason="Dry run check",
            )
            # dry_run must NOT prevent real application later
            self.assertFalse(tracker.already_processed("1001"))

            tracker.record_job(
                job_id="1001",
                title="React Dev",
                company="Acme",
                url="https://www.naukri.com/job-1001",
                query="React Developer",
                status="applied",
                reason="Instant apply",
            )
            self.assertTrue(tracker.already_processed("1001"))
            self.assertEqual(tracker.get_today_applied_count(), 1)
            self.assertEqual(tracker.remaining_daily_quota(35), 34)

            tracker.mark_run_completed(status="completed", dry_run=False)

            reloaded = JobTracker(tracker_path)
            self.assertTrue(reloaded.already_processed("1001"))
            self.assertTrue(reloaded.has_completed_run_today())


class TestApplierGuards(unittest.TestCase):
    def _mock_page_with_button(self, button_text: str) -> MagicMock:
        page = MagicMock()
        page.url = "https://www.naukri.com/job-listings-react-dev-12345678"

        btn_loc = MagicMock()
        btn_loc.is_visible.return_value = True
        btn_loc.inner_text.return_value = button_text

        hidden_loc = MagicMock()
        hidden_loc.is_visible.return_value = False

        def locator_side_effect(selector: str):
            wrapper = MagicMock()
            if "Applied" in selector or "already-applied" in selector:
                wrapper.first = hidden_loc
            elif selector in ("button#apply-button", "button.apply-button"):
                wrapper.first = btn_loc
            else:
                wrapper.first = hidden_loc
            return wrapper

        page.locator.side_effect = locator_side_effect
        return page

    def test_skips_external_company_site(self) -> None:
        page = self._mock_page_with_button("Apply on company site")
        job = JobListing("12345678", "React Dev", "ExampleCorp", "Hyderabad", "4 Yrs", page.url, "React Developer")
        outcome = apply_to_job(page, job, QuestionnaireSolver(gemini_api_key=""), dry_run=False)
        self.assertEqual(outcome.status, "skipped_external")

    def test_dry_run_verifies_direct_apply_without_clicking(self) -> None:
        page = self._mock_page_with_button("Apply")
        job = JobListing("12345678", "React Dev", "ExampleCorp", "Hyderabad", "4 Yrs", page.url, "React Developer")
        outcome = apply_to_job(page, job, QuestionnaireSolver(gemini_api_key=""), dry_run=True)
        self.assertEqual(outcome.status, "dry_run")


if __name__ == "__main__":
    unittest.main()
