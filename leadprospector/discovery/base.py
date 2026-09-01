from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional
from leadprospector.config import settings


@dataclass
class RawLead:
    source: str
    source_id: str
    email: Optional[str] = None
    phone: Optional[str] = None
    whatsapp: Optional[str] = None
    linkedin_url: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    full_name: Optional[str] = None
    title: Optional[str] = None
    company: Optional[str] = None
    company_domain: Optional[str] = None
    industry: Optional[str] = None
    company_size: Optional[str] = None
    location: Optional[str] = None
    country: Optional[str] = None
    raw_data: Optional[dict] = None


class BaseScraper(ABC):
    def __init__(self, config: dict = None):
        self.config = config or {}
        self.daily_limit = settings.discovery.daily_limit
        self.scraped_today = 0

    @abstractmethod
    async def search(self, query: str, limit: int = 10) -> list[RawLead]:
        pass

    @abstractmethod
    async def enrich(self, lead: RawLead) -> RawLead:
        pass

    def can_scrape(self, count: int = 1) -> bool:
        return self.scraped_today + count <= self.daily_limit

    def increment_scraped(self, count: int = 1):
        self.scraped_today += count


class ScraperRegistry:
    _scrapers: dict[str, BaseScraper] = {}

    @classmethod
    def register(cls, name: str, scraper: BaseScraper):
        cls._scrapers[name] = scraper

    @classmethod
    def get(cls, name: str) -> Optional[BaseScraper]:
        return cls._scrapers.get(name)

    @classmethod
    def all(cls) -> list[BaseScraper]:
        return list(cls._scrapers.values())

    @classmethod
    def names(cls) -> list[str]:
        return list(cls._scrapers.keys())