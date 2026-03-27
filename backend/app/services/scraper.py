"""
Scraper Engine
==============
Discovers and extracts text from job pages on a company website.

Discovery strategy (in order):
  1. sitemap.xml  — parses XML and filters job-related <loc> entries
  2. Common paths — HEAD-probes a curated list of known job page paths
  3. Homepage nav — parses <a> tags on the front page for job-related hrefs/text

All strategies are run concurrently; results are deduplicated before fetching.
"""
from __future__ import annotations

import asyncio
import logging
import re
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.models.schemas import JobPage

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

JOB_KEYWORDS: frozenset[str] = frozenset([
    "jobb", "karriar", "karriär", "jobs", "vacancies",
    "lediga", "tjanster", "tjänster", "jobba", "rekrytering",
    "work-with-us", "join-us", "careers", "employment",
    "hiring", "open-positions", "opportunities", "join",
    "annons", "annonser", "ledigtjanst",
])

COMMON_JOB_PATHS: list[str] = [
    "/jobb",
    "/karriar",
    "/karriär",
    "/jobs",
    "/careers",
    "/vacancies",
    "/lediga-tjanster",
    "/lediga-tjänster",
    "/jobba-hos-oss",
    "/work-with-us",
    "/join-us",
    "/om-oss/jobb",
    "/om-oss/karriar",
    "/about/jobs",
    "/about/careers",
    "/en/jobs",
    "/sv/jobb",
    "/rekrytering",
    "/employment",
    "/open-positions",
]

REQUEST_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; GeoJobMatcher/1.0; "
        "https://github.com/yourusername/geojob-matcher)"
    ),
    "Accept-Language": "sv-SE,sv;q=0.9,en;q=0.8",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

MAX_TEXT_LENGTH = 8_000   # chars — caps content sent to LLM
MIN_TEXT_LENGTH = 150     # chars — skip effectively empty pages


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _normalise(url: str) -> str:
    """Lowercase and strip trailing slash for deduplication."""
    return url.lower().rstrip("/")


def _is_job_related(text: str) -> bool:
    """Return True if text contains any job keyword."""
    normalised = re.sub(r"[-_/]", " ", text.lower())
    return any(kw.replace("-", " ") in normalised for kw in JOB_KEYWORDS)


def _same_domain(base: str, url: str) -> bool:
    """Return True if url belongs to the same registered domain as base."""
    try:
        base_host = urlparse(base).netloc.removeprefix("www.")
        url_host = urlparse(url).netloc.removeprefix("www.")
        return url_host == "" or url_host == base_host
    except Exception:
        return False


def _to_absolute(base: str, href: str) -> str | None:
    """Convert a potentially relative href to an absolute https/http URL."""
    try:
        full = urljoin(base, href.strip())
        if urlparse(full).scheme in ("http", "https"):
            return full.rstrip("/")
    except Exception:
        pass
    return None


def _extract_text(html: str) -> str:
    """Strip boilerplate tags and return clean plain text."""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "nav", "footer", "header", "aside", "meta"]):
        tag.decompose()
    raw = soup.get_text(separator=" ")
    return re.sub(r"\s+", " ", raw).strip()


def _ensure_scheme(url: str) -> str:
    if not url.startswith(("http://", "https://")):
        return "https://" + url
    return url


# ---------------------------------------------------------------------------
# Scraper class
# ---------------------------------------------------------------------------

class JobScraper:
    """
    Usage (async context manager):

        async with JobScraper() as scraper:
            pages = await scraper.scrape_company("https://example.se", "Example AB")
    """

    def __init__(
        self,
        timeout_s: float = 10.0,
        max_pages: int = 5,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._timeout = httpx.Timeout(timeout_s, connect=5.0)
        self._max_pages = max_pages
        self._client = client
        self._owns_client = client is None

    async def __aenter__(self) -> "JobScraper":
        if self._owns_client:
            self._client = httpx.AsyncClient(
                headers=REQUEST_HEADERS,
                timeout=self._timeout,
                follow_redirects=True,
                max_redirects=5,
            )
        return self

    async def __aexit__(self, *_) -> None:
        if self._owns_client and self._client:
            await self._client.aclose()

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    async def scrape_company(self, base_url: str, company_name: str) -> list[JobPage]:
        """
        Discover and scrape job pages for a company website.

        Returns:
            List of JobPage objects (may be empty if no job pages found).
        """
        base_url = _ensure_scheme(base_url)
        logger.info("Scraping %s (%s)", base_url, company_name)

        candidate_urls = await self._discover(base_url)
        if not candidate_urls:
            logger.info("No job pages found for %s", base_url)
            return []

        # Respect max_pages limit
        candidate_urls = list(candidate_urls)[: self._max_pages]
        logger.info("Fetching %d candidate page(s) for %s", len(candidate_urls), company_name)

        tasks = [self._fetch_page(url, company_name) for url in candidate_urls]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        pages: list[JobPage] = []
        for r in results:
            if isinstance(r, JobPage):
                pages.append(r)
            elif isinstance(r, Exception):
                logger.debug("Fetch error: %s", r)

        return pages

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------

    async def _discover(self, base_url: str) -> set[str]:
        """Run all discovery strategies concurrently and merge results."""
        sitemap_task = asyncio.create_task(self._from_sitemap(base_url))
        paths_task = asyncio.create_task(self._probe_paths(base_url))
        homepage_task = asyncio.create_task(self._from_homepage(base_url))

        results = await asyncio.gather(sitemap_task, paths_task, homepage_task, return_exceptions=True)

        found: set[str] = set()
        for result in results:
            if isinstance(result, list):
                found.update(_normalise(u) for u in result)

        return found

    async def _from_sitemap(self, base_url: str) -> list[str]:
        """Parse /sitemap.xml and return job-related URLs."""
        sitemap_url = urljoin(base_url, "/sitemap.xml")
        urls: list[str] = []
        try:
            resp = await self._client.get(sitemap_url)
            if resp.status_code != 200:
                return urls
            soup = BeautifulSoup(resp.text, "lxml-xml")
            for loc in soup.find_all("loc"):
                url = loc.text.strip()
                if _is_job_related(url) and _same_domain(base_url, url):
                    urls.append(url)
            logger.debug("Sitemap: found %d job URLs on %s", len(urls), base_url)
        except Exception as exc:
            logger.debug("Sitemap unavailable for %s: %s", base_url, exc)
        return urls

    async def _probe_paths(self, base_url: str) -> list[str]:
        """HEAD-probe common job page paths (fast, minimal bandwidth)."""
        found: list[str] = []
        tasks = {
            path: asyncio.create_task(self._head_ok(urljoin(base_url, path)))
            for path in COMMON_JOB_PATHS
        }
        await asyncio.gather(*tasks.values(), return_exceptions=True)
        for path, task in tasks.items():
            try:
                if task.result() is True:
                    found.append(urljoin(base_url, path))
            except Exception:
                pass
        logger.debug("Path probe: found %d paths on %s", len(found), base_url)
        return found

    async def _from_homepage(self, base_url: str) -> list[str]:
        """Parse homepage <a> tags for job-related links."""
        found: list[str] = []
        try:
            resp = await self._client.get(base_url)
            if resp.status_code >= 400:
                return found
            soup = BeautifulSoup(resp.text, "lxml")
            for anchor in soup.find_all("a", href=True):
                href: str = anchor["href"].strip()
                link_text: str = anchor.get_text(strip=True)
                if _is_job_related(href) or _is_job_related(link_text):
                    absolute = _to_absolute(base_url, href)
                    if absolute and _same_domain(base_url, absolute):
                        found.append(absolute)
            logger.debug("Homepage: found %d job links on %s", len(found), base_url)
        except Exception as exc:
            logger.debug("Homepage parse failed for %s: %s", base_url, exc)
        return list(set(found))

    async def _head_ok(self, url: str) -> bool:
        """Return True if URL responds with a non-4xx status."""
        try:
            resp = await self._client.head(url)
            return resp.status_code < 400
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Fetching & extraction
    # ------------------------------------------------------------------

    async def _fetch_page(self, url: str, company_name: str) -> JobPage | None:
        """Fetch a URL and return a JobPage, or None if unusable."""
        try:
            resp = await self._client.get(url)
            if resp.status_code >= 400:
                return None

            soup = BeautifulSoup(resp.text, "lxml")
            title = soup.title.string.strip() if soup.title and soup.title.string else url
            text = _extract_text(resp.text)

            if len(text) < MIN_TEXT_LENGTH:
                logger.debug("Skipping near-empty page: %s", url)
                return None

            return JobPage(
                url=url,
                title=title,
                text_content=text[:MAX_TEXT_LENGTH],
                company_name=company_name,
            )
        except Exception as exc:
            logger.debug("Could not fetch %s: %s", url, exc)
            return None
