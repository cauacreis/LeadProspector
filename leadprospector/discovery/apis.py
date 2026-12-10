import asyncio
from typing import Optional
import httpx
from loguru import logger

from leadprospector.discovery.base import BaseScraper, RawLead, ScraperRegistry
from leadprospector.config import settings


class ApolloScraper(BaseScraper):
    """Enhanced Apollo.io integration for LinkedIn data and B2B lead generation."""
    
    def __init__(self, config: dict = None):
        super().__init__(config)
        self.api_key = config.get("api_key") or getattr(settings.discovery, "apollo_key", "") or settings.discovery.__dict__.get("apollo_key", "")
        self.base_url = "https://api.apollo.io/v1"
        self.headers = {
            "Content-Type": "application/json",
            "Cache-Control": "no-cache",
        }

    async def search(self, query: str, limit: int = 10) -> list[RawLead]:
        if not self.api_key or not self.can_scrape(limit):
            return []

        # Try multiple search approaches
        leads = []
        
        # 1. Mixed people search (broad)
        leads.extend(await self._mixed_people_search(query, limit))
        
        # 2. If we need more, try organization search then people search
        if len(leads) < limit:
            orgs = await self._organization_search(query, min(5, limit // 2))
            for org in orgs:
                if len(leads) >= limit:
                    break
                people = await self._people_search_by_organization(org.get("id"), limit - len(leads))
                leads.extend(people)
        
        return leads[:limit]

    async def _mixed_people_search(self, query: str, limit: int) -> list[RawLead]:
        leads = []
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                params = {
                    "api_key": self.api_key,
                    "q_keywords": query,
                    "per_page": min(limit, 100),
                    "reveal_personal_emails": "true",
                    "reveal_phone_numbers": "true",
                }
                resp = await client.get(f"{self.base_url}/mixed_people/search", params=params)
                data = resp.json()

                for person in data.get("people", [])[:limit]:
                    lead = self._person_to_lead(person)
                    leads.append(lead)
                    self.increment_scraped(1)

            except Exception as e:
                logger.error(f"Apollo mixed_people_search failed: {e}")

        return leads

    async def _organization_search(self, query: str, limit: int) -> list[dict]:
        orgs = []
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                params = {
                    "api_key": self.api_key,
                    "q_keywords": query,
                    "per_page": min(limit, 50),
                }
                resp = await client.post(f"{self.base_url}/organizations/search", json=params)
                data = resp.json()
                orgs = data.get("organizations", [])
            except Exception as e:
                logger.error(f"Apollo organization_search failed: {e}")
        return orgs

    async def _people_search_by_organization(self, org_id: str, limit: int) -> list[RawLead]:
        leads = []
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                params = {
                    "api_key": self.api_key,
                    "organization_ids[]": org_id,
                    "per_page": min(limit, 100),
                    "reveal_personal_emails": "true",
                    "reveal_phone_numbers": "true",
                    "person_titles[]": ["CTO", "VP Engineering", "Head of Engineering", "Engineering Manager", "Technical Lead", "Founder", "Co-founder", "CEO", "VP Product", "Head of Product"],
                }
                resp = await client.post(f"{self.base_url}/people/search", json=params)
                data = resp.json()

                for person in data.get("people", [])[:limit]:
                    lead = self._person_to_lead(person)
                    leads.append(lead)
                    self.increment_scraped(1)

            except Exception as e:
                logger.error(f"Apollo people_search_by_org failed: {e}")

        return leads

    async def search_people_advanced(self, filters: dict, limit: int = 50) -> list[RawLead]:
        """Advanced people search with multiple filters."""
        if not self.api_key or not self.can_scrape(limit):
            return []

        leads = []
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                payload = {
                    "api_key": self.api_key,
                    "per_page": min(limit, 100),
                    "reveal_personal_emails": "true",
                    "reveal_phone_numbers": "true",
                    **filters,
                }
                resp = await client.post(f"{self.base_url}/people/search", json=payload)
                data = resp.json()

                for person in data.get("people", [])[:limit]:
                    lead = self._person_to_lead(person)
                    leads.append(lead)
                    self.increment_scraped(1)

            except Exception as e:
                logger.error(f"Apollo advanced people search failed: {e}")

        return leads

    async def enrich_person(self, email: str = None, linkedin_url: str = None, domain: str = None) -> Optional[RawLead]:
        """Enrich a single person by email, LinkedIn URL, or domain."""
        if not self.api_key:
            return None

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                payload = {"api_key": self.api_key, "reveal_personal_emails": "true", "reveal_phone_numbers": "true"}
                
                if email:
                    payload["email"] = email
                elif linkedin_url:
                    payload["linkedin_url"] = linkedin_url
                elif domain:
                    payload["domain"] = domain
                else:
                    return None

                resp = await client.post(f"{self.base_url}/people/match", json=payload)
                data = resp.json()

                person = data.get("person")
                if person:
                    return self._person_to_lead(person)

            except Exception as e:
                logger.error(f"Apollo person enrichment failed: {e}")

        return None

    async def enrich_company(self, domain: str) -> Optional[dict]:
        """Enrich company data by domain."""
        if not self.api_key:
            return None

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.post(
                    f"{self.base_url}/organizations/enrich",
                    json={"api_key": self.api_key, "domain": domain}
                )
                data = resp.json()
                return data.get("organization")

            except Exception as e:
                logger.error(f"Apollo company enrichment failed: {e}")

        return None

    def _person_to_lead(self, person: dict) -> RawLead:
        org = person.get("organization", {})
        
        # Extract phone
        phone = None
        if person.get("phone_numbers"):
            phone = person["phone_numbers"][0].get("sanitized_number")
        elif person.get("organization", {}).get("phone"):
            phone = person["organization"]["phone"]

        # Extract LinkedIn
        linkedin = person.get("linkedin_url") or org.get("linkedin_url")

        # Extract technology stack
        tech_stack = []
        if org.get("technologies"):
            tech_stack = [t.get("name") for t in org["technologies"] if t.get("name")]

        # Extract funding info
        funding = {}
        if org.get("funding_data"):
            funding = {
                "total_funding": org["funding_data"].get("total_funding"),
                "latest_funding_date": org["funding_data"].get("latest_funding_date"),
                "latest_funding_amount": org["funding_data"].get("latest_funding_amount"),
                "investors": org["funding_data"].get("investors"),
            }

        return RawLead(
            source="apollo",
            source_id=person.get("id"),
            email=person.get("email"),
            phone=phone,
            linkedin_url=linkedin,
            first_name=person.get("first_name"),
            last_name=person.get("last_name"),
            title=person.get("title"),
            company=org.get("name") or person.get("organization_name"),
            company_domain=org.get("website_url") or org.get("domain"),
            industry=org.get("industry") or org.get("industry_tag"),
            company_size=str(org.get("estimated_num_employees")) if org.get("estimated_num_employees") else None,
            location=person.get("city") or org.get("city"),
            country=person.get("country") or org.get("country"),
            raw_data={
                **person,
                "organization": org,
                "tech_stack": tech_stack,
                "funding": funding,
                "intent_signals": self._extract_intent_signals(person, org),
            },
        )

    def _extract_intent_signals(self, person: dict, org: dict) -> dict:
        signals = {
            "hiring": False,
            "funding_recent": False,
            "tech_stack_match": False,
            "growth_indicators": [],
        }
        
        # Hiring signals
        if org.get("job_postings_count", 0) > 0:
            signals["hiring"] = True
            signals["growth_indicators"].append(f"hiring_{org['job_postings_count']}_roles")
        
        # Funding signals
        if org.get("funding_data", {}).get("latest_funding_date"):
            from datetime import datetime, timedelta
            try:
                latest = datetime.fromisoformat(org["funding_data"]["latest_funding_date"].replace("Z", "+00:00"))
                if latest > datetime.now() - timedelta(days=365):
                    signals["funding_recent"] = True
                    signals["growth_indicators"].append("recent_funding")
            except:
                pass
        
        # Tech stack
        tech_stack = [t.get("name", "").lower() for t in org.get("technologies", [])]
        target_techs = ["react", "node", "python", "aws", "kubernetes", "postgresql", "typescript"]
        if any(t in tech_stack for t in target_techs):
            signals["tech_stack_match"] = True
            signals["growth_indicators"].append("modern_tech_stack")
        
        return signals

    async def enrich(self, lead: RawLead) -> RawLead:
        # Enrich with company data if we have domain
        if lead.company_domain and not lead.raw_data.get("apollo_company_enriched"):
            company_data = await self.enrich_company(lead.company_domain)
            if company_data:
                lead.raw_data = lead.raw_data or {}
                lead.raw_data["apollo_company"] = company_data
                lead.raw_data["apollo_company_enriched"] = True
                
                # Update lead with company data
                lead.industry = lead.industry or company_data.get("industry")
                lead.company_size = lead.company_size or str(company_data.get("estimated_num_employees"))
                lead.location = lead.location or company_data.get("city")
                lead.country = lead.country or company_data.get("country")
        
        return lead


class HunterScraper(BaseScraper):
    def __init__(self, config: dict = None):
        super().__init__(config)
        self.api_key = config.get("api_key") or getattr(settings.discovery, "hunter_key", "") or settings.discovery.__dict__.get("hunter_key", "")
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
                        "type": "personal",
                    }
                    resp = await client.get(f"{self.base_url}/domain-search", params=params)
                    data = resp.json()

                    for email_data in data.get("data", {}).get("emails", [])[:limit]:
                        lead = RawLead(
                            source="hunter",
                            source_id=str(email_data.get("id")),
                            email=email_data.get("value"),
                            first_name=email_data.get("first_name"),
                            last_name=email_data.get("last_name"),
                            title=email_data.get("position"),
                            company=domain,
                            company_domain=domain,
                            confidence=email_data.get("confidence"),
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

    async def email_finder(self, domain: str, first_name: str, last_name: str) -> Optional[dict]:
        """Find email for a specific person at a domain."""
        if not self.api_key:
            return None

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.get(
                    f"{self.base_url}/email-finder",
                    params={
                        "api_key": self.api_key,
                        "domain": domain,
                        "first_name": first_name,
                        "last_name": last_name,
                    },
                )
                return resp.json().get("data")
            except Exception as e:
                logger.error(f"Hunter email finder failed: {e}")
                return None

    async def enrich(self, lead: RawLead) -> RawLead:
        if lead.email:
            verification = await self.verify_email(lead.email)
            lead.raw_data = lead.raw_data or {}
            lead.raw_data["email_verification"] = verification
        return lead


class ClearbitScraper(BaseScraper):
    def __init__(self, config: dict = None):
        super().__init__(config)
        self.api_key = config.get("api_key") or getattr(settings.discovery, "clearbit_key", "") or settings.discovery.__dict__.get("clearbit_key", "")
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
                lead.industry = lead.industry or company_data.get("category", {}).get("industryGroup")
                lead.company_size = lead.company_size or str(company_data.get("metrics", {}).get("employees"))
                lead.location = lead.location or company_data.get("geo", {}).get("city")
                lead.country = lead.country or company_data.get("geo", {}).get("countryCode")
                lead.raw_data = lead.raw_data or {}
                lead.raw_data["clearbit"] = company_data
        return lead


class CrunchbaseScraper(BaseScraper):
    """Crunchbase integration for funding/growth signals."""
    
    def __init__(self, config: dict = None):
        super().__init__(config)
        self.api_key = config.get("api_key") or getattr(settings.discovery, "crunchbase_key", "") or settings.discovery.__dict__.get("crunchbase_key", "")
        self.base_url = "https://api.crunchbase.com/api/v4"

    async def search(self, query: str, limit: int = 10) -> list[RawLead]:
        if not self.api_key or not self.can_scrape(limit):
            return []

        leads = []
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                headers = {"X-cb-user-key": self.api_key}
                params = {
                    "query": query,
                    "limit": min(limit, 50),
                    "field_ids": "identifier,short_description,website,linkedin,facebook,twitter,location_identifiers,num_employees_enum,founded_on,last_funding_on,last_funding_total,investors",
                }
                resp = await client.get(f"{self.base_url}/searches/organizations", params=params, headers=headers)
                data = resp.json()

                for entity in data.get("entities", [])[:limit]:
                    props = entity.get("properties", {})
                    lead = RawLead(
                        source="crunchbase",
                        source_id=entity.get("uuid"),
                        company=props.get("identifier", {}).get("value"),
                        company_domain=props.get("website", {}).get("value"),
                        linkedin_url=props.get("linkedin", {}).get("value"),
                        industry=props.get("category_groups_list"),
                        company_size=props.get("num_employees_enum"),
                        location=", ".join([loc.get("value") for loc in props.get("location_identifiers", [])]),
                        raw_data={
                            **props,
                            "funding_total": props.get("last_funding_total"),
                            "last_funding_date": props.get("last_funding_on"),
                            "investors": props.get("investors"),
                        },
                    )
                    leads.append(lead)
                    self.increment_scraped(1)

            except Exception as e:
                logger.error(f"Crunchbase search failed: {e}")

        return leads

    async def enrich(self, lead: RawLead) -> RawLead:
        return lead


class HarmonicScraper(BaseScraper):
    """Harmonic.ai integration for startup discovery."""
    
    def __init__(self, config: dict = None):
        super().__init__(config)
        self.api_key = config.get("api_key") or getattr(settings.discovery, "harmonic_key", "") or settings.discovery.__dict__.get("harmonic_key", "")
        self.base_url = "https://api.harmonic.ai"

    async def search(self, query: str, limit: int = 10) -> list[RawLead]:
        if not self.api_key or not self.can_scrape(limit):
            return []

        leads = []
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                headers = {"Authorization": f"Bearer {self.api_key}"}
                params = {
                    "query": query,
                    "limit": min(limit, 50),
                }
                resp = await client.get(f"{self.base_url}/companies/search", params=params, headers=headers)
                data = resp.json()

                for company in data.get("results", [])[:limit]:
                    lead = RawLead(
                        source="harmonic",
                        source_id=company.get("id"),
                        company=company.get("name"),
                        company_domain=company.get("domain"),
                        linkedin_url=company.get("linkedin_url"),
                        industry=company.get("industry"),
                        company_size=str(company.get("employee_count")) if company.get("employee_count") else None,
                        location=company.get("location"),
                        raw_data={
                            **company,
                            "funding_stage": company.get("funding_stage"),
                            "total_funding": company.get("total_funding"),
                            "investors": company.get("investors"),
                            "growth_score": company.get("growth_score"),
                        },
                    )
                    leads.append(lead)
                    self.increment_scraped(1)

            except Exception as e:
                logger.error(f"Harmonic search failed: {e}")

        return leads

    async def enrich(self, lead: RawLead) -> RawLead:
        return lead


class BuiltWithScraper(BaseScraper):
    """BuiltWith integration for technology stack detection."""
    
    def __init__(self, config: dict = None):
        super().__init__(config)
        self.api_key = config.get("api_key") or getattr(settings.discovery, "builtwith_key", "") or settings.discovery.__dict__.get("builtwith_key", "")
        self.base_url = "https://api.builtwith.com/v20"

    async def search_by_technology(self, technology: str, limit: int = 10) -> list[RawLead]:
        if not self.api_key or not self.can_scrape(limit):
            return []

        leads = []
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                params = {
                    "KEY": self.api_key,
                    "TECH": technology,
                    "LIMIT": min(limit, 100),
                    "FORMAT": "json",
                }
                resp = await client.get(f"{self.base_url}/api.json", params=params)
                data = resp.json()

                for result in data.get("Results", [])[:limit]:
                    lead = RawLead(
                        source="builtwith",
                        source_id=result.get("Domain"),
                        company_domain=result.get("Domain"),
                        company=result.get("Domain"),
                        raw_data={
                            "technologies": result.get("Result", {}).get("Paths", []),
                            "meta": result.get("Meta", {}),
                        },
                    )
                    leads.append(lead)
                    self.increment_scraped(1)

            except Exception as e:
                logger.error(f"BuiltWith search failed: {e}")

        return leads

    async def enrich_company(self, domain: str) -> Optional[dict]:
        if not self.api_key:
            return None

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                params = {"KEY": self.api_key, "LOOKUP": domain, "FORMAT": "json"}
                resp = await client.get(f"{self.base_url}/api.json", params=params)
                return resp.json()
            except Exception as e:
                logger.error(f"BuiltWith enrichment failed: {e}")
        return None

    async def search(self, query: str, limit: int = 10) -> list[RawLead]:
        return await self.search_by_technology(query, limit)

    async def enrich(self, lead: RawLead) -> RawLead:
        if lead.company_domain:
            data = await self.enrich_company(lead.company_domain)
            if data:
                lead.raw_data = lead.raw_data or {}
                lead.raw_data["builtwith"] = data
        return lead


ScraperRegistry.register("apollo", ApolloScraper())
ScraperRegistry.register("hunter", HunterScraper())
ScraperRegistry.register("clearbit", ClearbitScraper())
ScraperRegistry.register("crunchbase", CrunchbaseScraper())
ScraperRegistry.register("harmonic", HarmonicScraper())
ScraperRegistry.register("builtwith", BuiltWithScraper())