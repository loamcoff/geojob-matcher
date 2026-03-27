"""
AI Matcher (Step 2)
===================
Compares a CV against scraped job page text using an LLM and returns a
ranked list of matches with score and reasoning.

Supports:
  - Anthropic Claude (default)
  - OpenAI GPT-4o

Provider is selected via LLM_PROVIDER in .env.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from app.core.config import settings
from app.models.schemas import JobMatch, JobPage

logger = logging.getLogger(__name__)

MATCH_PROMPT = """\
You are a recruitment assistant. Compare the candidate's CV with the job page text below.

CV:
{cv_text}

---
Company: {company_name}
Job page URL: {url}
Job page text:
{job_text}
---

Respond with a JSON object (no markdown, raw JSON only):
{{
  "score": <float 0.0–1.0>,
  "job_title": "<inferred job title or null>",
  "reasoning": "<2–3 sentences explaining the match or mismatch>",
  "snippet": "<most relevant sentence from the job text>"
}}

Score guide:
  0.8–1.0 : Strong match — skills and experience align well
  0.5–0.7 : Partial match — some relevant overlap
  0.2–0.4 : Weak match — little overlap
  0.0–0.1 : No match
"""


async def match_cv_to_pages(
    cv_text: str,
    job_pages: list[JobPage],
    min_score: float = 0.3,
) -> list[JobMatch]:
    """
    Run LLM matching for each job page against the CV.

    Args:
        cv_text:    The candidate's CV as plain text.
        job_pages:  List of scraped job pages.
        min_score:  Matches below this score are filtered out.

    Returns:
        Sorted list of JobMatch objects (highest score first).
    """
    if not job_pages:
        return []

    import asyncio
    tasks = [_match_single(cv_text, page) for page in job_pages]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    matches: list[JobMatch] = []
    for r in results:
        if isinstance(r, JobMatch) and r.score >= min_score:
            matches.append(r)
        elif isinstance(r, Exception):
            logger.warning("Match error: %s", r)

    return sorted(matches, key=lambda m: m.score, reverse=True)


async def _match_single(cv_text: str, page: JobPage) -> JobMatch:
    """Call LLM for a single job page and parse the response."""
    prompt = MATCH_PROMPT.format(
        cv_text=cv_text[:3000],        # cap CV length
        company_name=page.company_name,
        url=page.url,
        job_text=page.text_content[:4000],  # cap job text length
    )

    if settings.LLM_PROVIDER == "openai" and settings.OPENAI_API_KEY:
        raw = await _call_openai(prompt)
    elif settings.ANTHROPIC_API_KEY:
        raw = await _call_anthropic(prompt)
    else:
        raise RuntimeError(
            "No LLM API key configured. Set ANTHROPIC_API_KEY or OPENAI_API_KEY in .env"
        )

    return _parse_response(raw, page)


def _parse_response(raw: str, page: JobPage) -> JobMatch:
    """Parse LLM JSON response into a JobMatch."""
    try:
        data: dict[str, Any] = json.loads(raw.strip())
    except json.JSONDecodeError:
        # Try to extract JSON block if model adds surrounding text
        import re
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        data = json.loads(m.group()) if m else {}

    return JobMatch(
        company_name=page.company_name,
        job_url=page.url,
        job_title=data.get("job_title"),
        score=float(data.get("score", 0.0)),
        reasoning=data.get("reasoning", ""),
        snippet=data.get("snippet"),
    )


# ---------------------------------------------------------------------------
# Provider implementations
# ---------------------------------------------------------------------------

async def _call_anthropic(prompt: str) -> str:
    import anthropic

    client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
    message = await client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=512,
        messages=[{"role": "user", "content": prompt}],
    )
    return message.content[0].text


async def _call_openai(prompt: str) -> str:
    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
    response = await client.chat.completions.create(
        model="gpt-4o",
        messages=[{"role": "user", "content": prompt}],
        max_tokens=512,
        response_format={"type": "json_object"},
    )
    return response.choices[0].message.content
