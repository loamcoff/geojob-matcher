"""FastAPI routes."""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException

from app.models.schemas import SearchRequest, SearchResponse, ScrapingResult
from app.services.company_finder import find_companies
from app.services.scraper import JobScraper
from app.services.matcher import match_cv_to_pages
from app.core.config import settings

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/search", response_model=SearchResponse)
async def search_jobs(req: SearchRequest) -> SearchResponse:
    """
    Full pipeline:
      1. Find companies near the postal code
      2. Scrape their websites for job pages
      3. Match job pages against the provided CV
      4. Return ranked matches
    """
    # Step 1: Find companies
    companies = await find_companies(
        postal_code=req.postal_code,
        radius_m=req.radius_m,
        max_results=req.max_companies,
    )
    if not companies:
        raise HTTPException(status_code=404, detail="No companies found for that postal code")

    # Step 2: Scrape job pages for each company
    all_job_pages = []
    async with JobScraper(
        timeout_s=settings.SCRAPER_TIMEOUT_S,
        max_pages=settings.SCRAPER_MAX_PAGES_PER_COMPANY,
    ) as scraper:
        for company in companies:
            if not company.website:
                continue
            try:
                pages = await scraper.scrape_company(company.website, company.name)
                all_job_pages.extend(pages)
            except Exception as exc:
                logger.warning("Scraping failed for %s: %s", company.name, exc)

    # Step 3: Match CV against job pages
    matches = await match_cv_to_pages(cv_text=req.cv_text, job_pages=all_job_pages)

    return SearchResponse(
        postal_code=req.postal_code,
        companies_searched=len(companies),
        job_pages_found=len(all_job_pages),
        matches=matches,
    )


@router.post("/scrape", response_model=list[ScrapingResult])
async def scrape_companies(postal_code: str, max_companies: int = 5) -> list[ScrapingResult]:
    """
    Debug endpoint: scrape companies for a postal code without CV matching.
    Returns raw scraping results to inspect discovered job pages.
    """
    companies = await find_companies(postal_code=postal_code, max_results=max_companies)
    results: list[ScrapingResult] = []

    async with JobScraper(
        timeout_s=settings.SCRAPER_TIMEOUT_S,
        max_pages=settings.SCRAPER_MAX_PAGES_PER_COMPANY,
    ) as scraper:
        for company in companies:
            if not company.website:
                continue
            try:
                pages = await scraper.scrape_company(company.website, company.name)
                results.append(ScrapingResult(company=company, job_pages=pages))
            except Exception as exc:
                results.append(ScrapingResult(company=company, job_pages=[], error=str(exc)))

    return results
