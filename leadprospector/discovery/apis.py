import asyncio
from typing import Optional
import httpx
from loguru import logger

from leadprospector.discovery.base import BaseScraper, RawLead, ScraperRegistry
from leadprospector.config import settings


class ApolloScraper(BaseScraper):
    def __init__(self, config: dict = None):
        super().__init__(config)
        self.api_key = config.get("api_key") or settings.discovery.__dict__.get("apollo_key", "")
        self.base_url = "https://api.apollo.io/v1"

    async def search(self, query: str, limit: int = 10) -> list[RawLead]:
        if not self.api_key or not self.can_scrape(limit):
            return []

        leads = []
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                params = {
                    "api_key": self.api_key,
                    "q_keywords": query,
                    "per_page": min(limit, 100),
                }
                resp = await client.get(f"{self.base_url}/mixed_people/search", params=params)
                data = resp.json()

                for person in data.get("people", [])[:limit]:
                    lead = RawLead(
                        source="apollo",
                        source_id=person.get("id"),
                        email=person.get("email"),
                        phone=person.get("phone_numbers", [{}])[0].get("sanitized_number") if person.get("phone_numbers") else None,
                        first_name=person.get("first_name"),
                        last_name=person.get("last_name"),
                        title=person.get("title"),
                        company=person.get("organization_name"),
                        company_domain=person.get("organization_website"),
                        industry=person.get("organization_industry"),
                        company_size=str(person.get("organization_num_employees")) if person.get("organization_num_employees") else None,
                        location=person.get("city"),
                        country=person.get("country"),
                        raw_data=person,
                    )
                    leads.append(lead)
                    self.increment_scraped(1)

            except Exception as e:
                logger.error(f"Apollo search failed: {e}")

        return leads

    async def enrich(self, lead: RawLead) -> RawLead:
        return lead


class HunterScraper(BaseScraper):
    def __init__(self, config: dict = None):
        super().__init__(config)
        self.api_key = config.get("api_key") or settings.discovery.__dict__.get("hunter_key", "")
        self.base_url = "https://api.hunter.io/v2"

    async def search(self, query: str, limit: int = 10) -> list[RawLead]:
        if not self.api_key or not self.can_scrape(limit):
            return []

        leads = []
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                domain = query
                if "@" not in query and "." in query:
                    params = {
                        "api_key": self.api_key,
                        "domain": domain,
                        "limit": min(limit, 100),
                    }
                    resp = await client.get(f"{self.base_url}/domain-search", params=params)
                    data = resp.json()

                    for email_data in data.get("data", {}).get("emails", [])[:limit]:
                        lead = RawLead(
                            source="hunter",
                            source_id=email_data.get("id"),
                            email=email_data.get("value"),
                            first_name=email_data.get("first_name"),
                            last_name=email_data.get("last_name"),
                            title=email_data.get("position"),
                            company=domain,
                            company_domain=domain,
                            raw_data=email_data,
                        )
                        leads.append(lead)
                        self.increment_scraped(1)

            except Exception as e:
                logger.error(f"Hunter search failed: {e}")

        return leads

    async def verify_email(self, email: str) -> dict:
        if not self.api_key:
            return {"status": "unknown"}

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.get(
                    f"{self.base_url}/email-verifier",
                    params={"api_key": self.api_key, "email": email},
                )
                return resp.json().get("data", {})
            except Exception as e:
                logger.error(f"Hunter verification failed: {e}")
                return {"status": "error"}

    async def enrich(self, lead: RawLead) -> RawLead:
        if lead.email:
            verification = await self.verify_email(lead.email)
            lead.raw_data = lead.raw_data or {}
            lead.raw_data["email_verification"] = verification
        return lead


class ClearbitScraper(BaseScraper):
    def __init__(self, config: dict = None):
        super().__init__(config)
        self.api_key = config.get("api_key") or settings.discovery.__dict__.get("clearbit_key", "")
        self.base_url = "https://company.clearbit.com/v2"

    async def enrich_company(self, domain: str) -> Optional[dict]:
        if not self.api_key:
            return None

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                headers = {"Authorization": f"Bearer {self.api_key}"}
                resp = await client.get(f"{self.base_url}/companies/find", params={"domain": domain}, headers=headers)
                if resp.status_code == 200:
                    return resp.json()
            except Exception as e:
                logger.error(f"Clearbit enrichment failed: {e}")
        return None

    async def search(self, query: str, limit: int = 10) -> list[RawLead]:
        return []

    async def enrich(self, lead: RawLead) -> RawLead:
        if lead.company_domain:
            company_data = await self.enrich_company(lead.company_domain)
            if company_data:
                lead.industry = company_data.get("category", {}).get("industryGroup")
                lead.company_size = str(company_data.get("metrics", {}).get("employees"))
                lead.location = company_data.get("geo", {}).get("city")
                lead.country = company_data.get("geo", {}).get("countryCode")
                lead.raw_data = lead.raw_data or {}
                lead.raw_data["clearbit"] = company_data
        return lead


ScraperRegistry.register("apollo", ApolloScraper())
ScraperRegistry.register("hunter", HunterScraper())
ScraperRegistry.register("clearbit", ClearbitScraper())