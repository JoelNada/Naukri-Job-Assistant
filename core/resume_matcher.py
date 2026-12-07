"""Resume-to-job description match scoring using Gemini AI with keyword fallback."""

from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING

import config

if TYPE_CHECKING:
    from playwright.sync_api import Page

logger = logging.getLogger(__name__)

_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
    "in", "is", "it", "of", "on", "or", "that", "the", "to", "was", "were", "will",
    "with", "you", "your", "we", "our", "they", "their", "this", "these", "those",
    "can", "should", "would", "could", "may", "might", "must", "shall", "not",
    "all", "any", "both", "each", "more", "most", "other", "some", "such", "than",
    "too", "very", "just", "into", "over", "after", "before", "between", "under",
    "above", "about", "against", "during", "through", "up", "down", "out", "off",
    "job", "role", "work", "team", "experience", "years", "skills", "required",
    "preferred", "responsibilities", "requirements", "company", "candidate",
}


def extract_job_description_from_page(page: Page, max_chars: int = 4000) -> str:
    """Extract job description text from a Naukri job detail page."""
    selectors = [
        "[class*='JDC__dang-inner-html']",
        ".styles_JDC__dang-inner-html__h0K4t",
        "section[class*='job-desc']",
        ".job-desc",
        "[class*='job-desc']",
        "main",
    ]
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.count() > 0:
                text = (loc.inner_text(timeout=2_000) or "").strip()
                if len(text) >= 80:
                    return text[:max_chars]
        except Exception:
            continue
    try:
        body_text = (page.locator("body").inner_text(timeout=2_000) or "").strip()
        return body_text[:max_chars]
    except Exception:
        return ""


def _fallback_keyword_score(resume_text: str, job_title: str, job_description: str) -> tuple[int, str]:
    """Compute a deterministic token-overlap match score (0-100) when Gemini is unavailable."""
    def _tokens(text: str) -> set[str]:
        words = re.findall(r"[a-zA-Z0-9+#.]{2,}", text.lower())
        return {w for w in words if w not in _STOP_WORDS and not w.isdigit()}

    jd_tokens = _tokens(f"{job_title} {job_description}")
    resume_tokens = _tokens(resume_text)
    if not jd_tokens or not resume_tokens:
        return 0, "Insufficient text for keyword matching"

    matched = sorted(jd_tokens & resume_tokens)
    # Scale overlap ratio: ~35%+ overlap of unique JD terms is typically a strong resume match
    ratio = len(matched) / max(1, min(len(jd_tokens), 60))
    score = max(0, min(100, int(round(ratio * 100))))
    top_matched = ", ".join(matched[:5]) if matched else "none"
    return score, f"Keyword overlap ({top_matched})"


def score_resume_job_match(
    resume_text: str,
    job_title: str,
    job_company: str,
    job_description: str,
    gemini_api_key: str | None = None,
) -> tuple[int, str]:
    """Score how well a resume matches a job description (0-100) with a short reason."""
    if not resume_text.strip():
        return 0, "No resume text available"
    if not job_description.strip() and not job_title.strip():
        return 0, "No job description available"

    api_key = (gemini_api_key or config.GEMINI_API_KEY or "").strip()
    if api_key:
        try:
            from google import genai  # type: ignore

            client = genai.Client(api_key=api_key)
            prompt = (
                "You are an ATS resume-to-job matcher. Compare the candidate resume against the job.\n"
                "Return ONLY valid JSON with two keys: "
                '{"score": <integer 0 to 100>, "reason": "<concise 6-12 word reason>"}.\n\n'
                f"Job Title: {job_title}\n"
                f"Company: {job_company}\n"
                f"Job Description:\n{job_description[:3500]}\n\n"
                f"Candidate Resume:\n{resume_text[:4500]}"
            )
            response = client.models.generate_content(
                model=config.GEMINI_MODEL or "gemini-3.8-flash",
                contents=prompt,
            )
            raw = (response.text or "").strip()
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            if match:
                data = json.loads(match.group(0))
                score = max(0, min(100, int(data.get("score", 0))))
                reason = str(data.get("reason", "")).strip() or "AI match evaluation"
                return score, reason
        except Exception as exc:
            logger.warning("Gemini resume match scoring failed, using keyword fallback: %s", exc)

    return _fallback_keyword_score(resume_text, job_title, job_description)
