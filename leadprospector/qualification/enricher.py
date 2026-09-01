from typing import Optional
from loguru import logger

from leadprospector.discovery.base import RawLead
from leadprospector.discovery.apis import HunterScraper, ClearbitScraper
from leadprospector.discovery.website import WebsiteCrawler
from leadprospector.config import settings


class LeadEnricher:
    def __init__(self):
        self.hunter = HunterScraper()
        self.clearbit = ClearbitScraper()
        self.website = WebsiteCrawler()

    async def enrich(self, lead: RawLead) -> RawLead:
        lead = await self._enrich_email(lead)
        lead = await self._enrich_company(lead)
        lead = await self._enrich_website(lead)
        return lead

    async def _enrich_email(self, lead: RawLead) -> RawLead:
        if not lead.email:
            if lead.company_domain:
                try:
                    leads = await self.hunter.search(lead.company_domain, limit=1)
                    if leads and leads[0].email:
                        lead.email = leads[0].email
                        lead.first_name = lead.first_name or leads[0].first_name
                        lead.last_name = lead.last_name or leads[0].last_name
                        lead.title = lead.title or leads[0].title
                except Exception as e:
                    logger.warning(f"Hunter enrichment failed: {e}")

        if lead.email and settings.qualification.verify_emails:
            try:
                verification = await self.hunter.verify_email(lead.email)
                lead.raw_data = lead.raw_data or {}
                lead.raw_data["email_verification"] = verification
            except Exception as e:
                logger.warning(f"Email verification failed: {e}")

        return lead

    async def _enrich_company(self, lead: RawLead) -> RawLead:
        if lead.company_domain:
            try:
                lead = await self.clearbit.enrich(lead)
            except Exception as e:
                logger.warning(f"Clearbit enrichment failed: {e}")
        return lead

    async def _enrich_website(self, lead: RawLead) -> RawLead:
        if lead.company_domain and (not lead.email or not lead.phone):
            try:
                lead = await self.website.enrich(lead)
            except Exception as e:
                logger.warning(f"Website enrichment failed: {e}")
        return lead


async def enrich_lead(lead: RawLead) -> RawLead:
    enricher = LeadEnricher()
    return await enricher.enrich(lead)