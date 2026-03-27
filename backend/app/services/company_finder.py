"""
Company Finder
==============
Retrieves companies near a given Swedish postal code.

Sources
-------
- "mock"          : Hard-coded sample data — good for local dev/testing.
- "google_places" : Google Places Nearby Search API.
                    Requires GOOGLE_PLACES_API_KEY in .env.
                    Geocodes the postal code, then searches within radius_m.

Extending
---------
To add a new source (e.g. Allabolag, SCB or a custom CSV), implement a
function matching the signature:

    async def _find_via_<name>(postal_code, radius_m, max_results) -> list[Company]

and add it as a branch in find_companies().
"""
from __future__ import annotations

import logging
from typing import Literal

import httpx

from app.models.schemas import Company
from app.core.config import settings

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Mock data (development / demo)
# ---------------------------------------------------------------------------

_MOCK: list[dict] = [
    {"name": "Spotify AB",          "website": "https://spotify.com",    "address": "Regeringsgatan 19", "postal_code": "11153"},
    {"name": "King",                "website": "https://king.com",        "address": "Sveavägen 44",      "postal_code": "11157"},
    {"name": "Klarna Bank AB",      "website": "https://klarna.com",      "address": "Sveavägen 46",      "postal_code": "11157"},
    {"name": "Mojang Studios",      "website": "https://minecraft.net",   "address": "Södermalmsallén 36","postal_code": "11828"},
    {"name": "Bambora",             "website": "https://bambora.com",     "address": "Kungsholmstorg 8",  "postal_code": "11221"},
    {"name": "iZettle",             "website": "https://izettle.com",     "address": "Regeringsgatan 59", "postal_code": "11156"},
    {"name": "Voi Technology",      "website": "https://voi.com",         "address": "Birger Jarlsgatan 57", "postal_code": "11356"},
    {"name": "Northvolt AB",        "website": "https://northvolt.com",   "address": "Rökerigatan 19",    "postal_code": "12139"},
    {"name": "Truecaller",          "website": "https://truecaller.com",  "address": "Kungsholmstorg 8",  "postal_code": "11221"},
    {"name": "Epidemic Sound",      "website": "https://epidemicsound.com","address": "Tegnérgatan 8",    "postal_code": "11158"},
]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

async def find_companies(
    postal_code: str,
    radius_m: int = 5_000,
    max_results: int = 10,
    source: Literal["mock", "google_places"] = "mock",
) -> list[Company]:
    """
    Return companies near the given postal code.

    Args:
        postal_code:  Swedish postal code, e.g. "11157" or "113 57".
        radius_m:     Search radius in metres (Google Places only).
        max_results:  Cap on returned companies.
        source:       "mock" uses built-in sample data; "google_places" calls Google API.
    """
    postal_code = postal_code.replace(" ", "")  # normalise "113 57" → "11357"

    if source == "google_places":
        if not settings.GOOGLE_PLACES_API_KEY:
            logger.warning("GOOGLE_PLACES_API_KEY not set — falling back to mock data")
        else:
            return await _find_via_google_places(postal_code, radius_m, max_results)

    return _find_mock(max_results)


# ---------------------------------------------------------------------------
# Mock
# ---------------------------------------------------------------------------

def _find_mock(max_results: int) -> list[Company]:
    """Return sample companies (postal code is ignored in mock mode)."""
    return [Company(**c) for c in _MOCK[:max_results]]


# ---------------------------------------------------------------------------
# Google Places
# ---------------------------------------------------------------------------

async def _find_via_google_places(
    postal_code: str, radius_m: int, max_results: int
) -> list[Company]:
    """
    Two-step Google API call:
      1. Geocoding API  — postal code → lat/lng
      2. Nearby Search  — lat/lng + radius → list of establishments

    Note: Nearby Search doesn't return company websites. A third call
    (Place Details) would be needed per company. For the MVP we fall back
    to a Google search URL that the scraper can skip (non-company domain).
    Set up Place Details to get real websites in production.
    """
    key = settings.GOOGLE_PLACES_API_KEY

    async with httpx.AsyncClient(timeout=10.0) as client:
        # Step 1: Geocode
        geo = await client.get(
            "https://maps.googleapis.com/maps/api/geocode/json",
            params={"address": f"{postal_code} Sweden", "key": key},
        )
        geo.raise_for_status()
        geo_data = geo.json()

        if not geo_data.get("results"):
            logger.warning("Geocoding returned no results for %s", postal_code)
            return []

        loc = geo_data["results"][0]["geometry"]["location"]
        lat, lng = loc["lat"], loc["lng"]
        logger.info("Geocoded %s → %.4f, %.4f", postal_code, lat, lng)

        # Step 2: Nearby Search
        places = await client.get(
            "https://maps.googleapis.com/maps/api/place/nearbysearch/json",
            params={
                "location": f"{lat},{lng}",
                "radius": radius_m,
                "type": "establishment",
                "key": key,
            },
        )
        places.raise_for_status()
        results = places.json().get("results", [])[:max_results]

        companies: list[Company] = []
        for p in results:
            # Fetch Place Details to get the website (one call per company)
            detail = await _get_place_details(client, p["place_id"], key)
            website = detail.get("website", "")
            if not website:
                continue  # Skip places without a website

            companies.append(
                Company(
                    name=p["name"],
                    website=website,
                    address=p.get("vicinity", ""),
                    postal_code=postal_code,
                    place_id=p.get("place_id"),
                )
            )

        return companies


async def _get_place_details(
    client: httpx.AsyncClient, place_id: str, api_key: str
) -> dict:
    """Fetch Place Details for a single place_id."""
    try:
        resp = await client.get(
            "https://maps.googleapis.com/maps/api/place/details/json",
            params={"place_id": place_id, "fields": "website,name", "key": api_key},
        )
        resp.raise_for_status()
        return resp.json().get("result", {})
    except Exception as exc:
        logger.debug("Place details failed for %s: %s", place_id, exc)
        return {}
