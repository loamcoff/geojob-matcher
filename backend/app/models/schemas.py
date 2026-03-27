"""Pydantic schemas for GeoJob Matcher."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, HttpUrl, field_validator


# ---------------------------------------------------------------------------
# Company
# ---------------------------------------------------------------------------

class Company(BaseModel):
    name: str
    website: str
    address: Optional[str] = None
    postal_code: str
    place_id: Optional[str] = None  # Google Places ID if applicable

    @field_validator("website")
    @classmethod
    def ensure_scheme(cls, v: str) -> str:
        if v and not v.startswith(("http://", "https://")):
            return "https://" + v
        return v


# ---------------------------------------------------------------------------
# Scraping
# ---------------------------------------------------------------------------

class JobPage(BaseModel):
    url: str
    title: str
    text_content: str
    company_name: str
    found_at: datetime = datetime.now()


class ScrapingResult(BaseModel):
    company: Company
    job_pages: list[JobPage]
    error: Optional[str] = None


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------

class JobMatch(BaseModel):
    company_name: str
    job_url: str
    job_title: Optional[str]
    score: float          # 0.0 – 1.0
    reasoning: str
    snippet: Optional[str] = None  # Short excerpt from the job page


# ---------------------------------------------------------------------------
# API Request / Response
# ---------------------------------------------------------------------------

class SearchRequest(BaseModel):
    postal_code: str
    cv_text: str
    radius_m: int = 5000
    max_companies: int = 10


class SearchResponse(BaseModel):
    postal_code: str
    companies_searched: int
    job_pages_found: int
    matches: list[JobMatch]
