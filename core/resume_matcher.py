"""Resume-to-job description match scoring using Gemini AI with keyword fallback."""

from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING

import config
from core.questionnaire import AI_LIMIT_MESSAGE, AiLimitError, create_genai_client, is_ai_limit_error
from core.stopping import interruptible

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


KEY_SKILLS_PREFIX = "Key Skills: "


def _extract_key_skills(page: Page) -> list[str]:
    """Return the skill tags Naukri shows under a job's description."""
    try:
        texts = page.locator("[class*='key-skill'] a, [class*='key-skill'] a span").all_inner_texts()
    except Exception as exc:
        logger.debug("Could not read key skills: %s", exc)
        return []
    return list(dict.fromkeys(text.strip() for text in texts if text.strip()))


def extract_job_description_from_page(page: Page, max_chars: int = 4000) -> str:
    """Extract key skills (on the first line, when shown) and description from a Naukri job page."""
    skills = _extract_key_skills(page)
    prefix = f"{KEY_SKILLS_PREFIX}{', '.join(skills)}\n" if skills else ""
    return (prefix + _extract_description(page))[:max_chars]


def _extract_description(page: Page) -> str:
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
                    return text
        except Exception:
            continue
    try:
        return (page.locator("body").inner_text(timeout=2_000) or "").strip()
    except Exception:
        return ""


def _tokens(text: str) -> set[str]:
    words = (word.strip(".") for word in re.findall(r"[a-zA-Z0-9+#.]+", text.lower()))
    return {w for w in words if w and w not in _STOP_WORDS and not w.isdigit()}


def _fallback_keyword_score(resume_text: str, job_title: str, job_description: str) -> tuple[int, str]:
    """Score a match without AI (0-100), from the job's key skills when listed, else from shared words."""
    resume_tokens = _tokens(resume_text)
    title_tokens = _tokens(job_title)
    first_line = job_description.split("\n", 1)[0]
    if first_line.startswith(KEY_SKILLS_PREFIX):
        skills = [s for s in first_line.removeprefix(KEY_SKILLS_PREFIX).split(", ") if _tokens(s)]
    else:
        skills = []

    if len(skills) >= 3 and resume_tokens:
        matched = [s for s in skills if _tokens(s) <= resume_tokens]
        # Listings name more skills than anyone has, so 60% of them counts as a full skills match.
        skill_part = min(1.0, len(matched) / len(skills) / 0.6)
        title_part = len(title_tokens & resume_tokens) / max(1, len(title_tokens))
        return round(70 * skill_part + 30 * title_part), f"{len(matched)} of {len(skills)} key skills ({', '.join(matched[:5]) or 'none'})"

    jd_tokens = title_tokens | _tokens(job_description)
    if not jd_tokens or not resume_tokens:
        return 0, "Insufficient text for keyword matching"
    shared = sorted(jd_tokens & resume_tokens)
    # Most words in a description are not skills: sharing 35% of them is already a strong match.
    ratio = len(shared) / min(len(jd_tokens), 60)
    return min(100, round(ratio / 0.35 * 100)), f"Keyword overlap ({', '.join(shared[:5]) or 'none'})"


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
            client = create_genai_client(api_key)
            prompt = (
                "You are an ATS resume-to-job matcher. Compare the candidate resume against the job.\n"
                "Return ONLY valid JSON with two keys: "
                '{"score": <integer 0 to 100>, "reason": "<concise 6-12 word reason>"}.\n\n'
                f"Job Title: {job_title}\n"
                f"Company: {job_company}\n"
                f"Job Description:\n{job_description[:3500]}\n\n"
                f"Candidate Resume:\n{resume_text[:4500]}"
            )
            response = interruptible(
                lambda: client.models.generate_content(model=config.GEMINI_MODEL or "gemini-3.8-flash", contents=prompt)
            )
            raw = (response.text or "").strip()
            match = re.search(r"\{.*\}", raw, re.DOTALL)
            if match:
                data = json.loads(match.group(0))
                score = max(0, min(100, int(data.get("score", 0))))
                reason = str(data.get("reason", "")).strip() or "AI match evaluation"
                return score, reason
        except Exception as exc:
            if is_ai_limit_error(exc):
                # A keyword score here could skip a good job as a low match only because the AI was unavailable.
                raise AiLimitError(AI_LIMIT_MESSAGE) from exc
            logger.warning("Gemini resume match scoring failed, using keyword fallback: %s", exc)

    return _fallback_keyword_score(resume_text, job_title, job_description)
