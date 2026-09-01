from leadprospector.discovery.base import BaseScraper, RawLead, ScraperRegistry
from leadprospector.discovery.google_maps import GoogleMapsScraper
from leadprospector.discovery.linkedin import LinkedInScraper
from leadprospector.discovery.apis import ApolloScraper, HunterScraper, ClearbitScraper
from leadprospector.discovery.website import WebsiteCrawler

__all__ = [
    "BaseScraper",
    "RawLead",
    "ScraperRegistry",
    "GoogleMapsScraper",
    "LinkedInScraper",
    "ApolloScraper",
    "HunterScraper",
    "ClearbitScraper",
    "WebsiteCrawler",
]


async def discover_leads(
    query: str,
    sources: list[str] = None,
    limit: int = 10,
) -> list[RawLead]:
    sources = sources or ["google_maps"]
    all_leads = []

    for source_name in sources:
        scraper = ScraperRegistry.get(source_name)
        if not scraper:
            continue

        try:
            leads = await scraper.search(query, limit)
            all_leads.extend(leads)
        except Exception as e:
            print(f"Error with {source_name}: {e}")

    return all_leads