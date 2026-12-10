from leadprospector.discovery.base import BaseScraper, RawLead, ScraperRegistry
from leadprospector.discovery.google_maps import GoogleMapsScraper
from leadprospector.discovery.linkedin import LinkedInScraper
from leadprospector.discovery.apis import (
    ApolloScraper, HunterScraper, ClearbitScraper,
    CrunchbaseScraper, HarmonicScraper, BuiltWithScraper
)
from leadprospector.discovery.website import WebsiteCrawler
from leadprospector.discovery.keyword_generator import (
    KeywordGenerator, SearchStrategy, 
    get_search_strategies, get_fallback_strategies
)
from leadprospector.discovery.orchestrator import (
    DiscoveryOrchestrator, DiscoveryJob, DiscoveryReport,
    run_discovery_cycle, run_strategy_by_name
)

__all__ = [
    "BaseScraper",
    "RawLead",
    "ScraperRegistry",
    "GoogleMapsScraper",
    "LinkedInScraper",
    "ApolloScraper",
    "HunterScraper",
    "ClearbitScraper",
    "CrunchbaseScraper",
    "HarmonicScraper",
    "BuiltWithScraper",
    "WebsiteCrawler",
    "KeywordGenerator",
    "SearchStrategy",
    "get_search_strategies",
    "get_fallback_strategies",
    "DiscoveryOrchestrator",
    "DiscoveryJob",
    "DiscoveryReport",
    "run_discovery_cycle",
    "run_strategy_by_name",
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