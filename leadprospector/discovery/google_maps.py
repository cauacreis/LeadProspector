import asyncio
import re
from typing import Optional
from playwright.async_api import async_playwright, Browser, Page
from loguru import logger

from leadprospector.discovery.base import BaseScraper, RawLead, ScraperRegistry
from leadprospector.config import settings


class GoogleMapsScraper(BaseScraper):
    def __init__(self, config: dict = None):
        super().__init__(config)
        self.browser: Optional[Browser] = None
        self.page: Optional[Page] = None
        self.headless = config.get("headless", True) if config else True

    async def __aenter__(self):
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()

    async def start(self):
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=self.headless,
            args=["--no-sandbox", "--disable-setuid-sandbox"],
        )
        self.page = await self.browser.new_page()
        await self.page.set_viewport_size({"width": 1280, "height": 720})

    async def close(self):
        if self.browser:
            await self.browser.close()
        if hasattr(self, "playwright"):
            await self.playwright.stop()

    async def search(self, query: str, limit: int = 10) -> list[RawLead]:
        if not self.can_scrape(limit):
            logger.warning(f"Daily limit reached for Google Maps scraper")
            return []

        if not self.page:
            await self.start()

        leads = []
        try:
            search_url = f"https://www.google.com/maps/search/{query.replace(' ', '+')}"
            logger.info(f"Searching Google Maps: {search_url}")
            await self.page.goto(search_url, wait_until="networkidle", timeout=60000)
            await asyncio.sleep(3)

            await self._scroll_results()

            cards = await self.page.query_selector_all('div[role="article"]')
            logger.info(f"Found {len(cards)} result cards")

            for i, card in enumerate(cards[:limit]):
                if not self.can_scrape(1):
                    break

                try:
                    lead = await self._extract_lead(card)
                    if lead:
                        leads.append(lead)
                        self.increment_scraped(1)
                except Exception as e:
                    logger.warning(f"Failed to extract lead {i}: {e}")
                    continue

        except Exception as e:
            logger.error(f"Google Maps search failed: {e}")

        return leads

    async def _scroll_results(self, max_scrolls: int = 5):
        for _ in range(max_scrolls):
            await self.page.mouse.wheel(0, 3000)
            await asyncio.sleep(1.5)

    async def _extract_lead(self, card) -> Optional[RawLead]:
        try:
            name_el = await card.query_selector('div[role="heading"]')
            name = await name_el.inner_text() if name_el else None

            address_el = await card.query_selector('div[data-item-address]')
            address = await address_el.inner_text() if address_el else None

            phone_el = await card.query_selector('button[data-item-id*="phone"]')
            phone = await phone_el.get_attribute("aria-label") if phone_el else None
            if phone:
                phone = phone.replace("Phone: ", "").strip()

            website_el = await card.query_selector('a[data-item-id*="authority"]')
            website = await website_el.get_attribute("href") if website_el else None

            rating_el = await card.query_selector('span[role="img"]')
            rating = await rating_el.get_attribute("aria-label") if rating_el else None

            review_el = await card.query_selector('span[aria-label*="review"]')
            reviews = await review_el.inner_text() if review_el else None

            category_el = await card.query_selector('button[jsaction*="category"]')
            category = await category_el.inner_text() if category_el else None

            link_el = await card.query_selector('a[href^="/maps/place/"]')
            place_url = await link_el.get_attribute("href") if link_el else None
            place_id = None
            if place_url:
                match = re.search(r"/place/[^/]+/([^/]+)", place_url)
                if match:
                    place_id = match.group(1)

            email = await self._find_email(name, website) if website else None

            return RawLead(
                source="google_maps",
                source_id=place_id or name,
                email=email,
                phone=phone,
                full_name=name,
                company=name,
                company_domain=self._extract_domain(website) if website else None,
                industry=category,
                location=address,
                raw_data={
                    "rating": rating,
                    "reviews": reviews,
                    "website": website,
                    "place_url": place_url,
                },
            )
        except Exception as e:
            logger.warning(f"Error extracting lead: {e}")
            return None

    async def _find_email(self, name: str, website: str) -> Optional[str]:
        try:
            if not self.page:
                return None

            contact_page = f"{website.rstrip('/')}/contact"
            await self.page.goto(contact_page, wait_until="networkidle", timeout=15000)
            await asyncio.sleep(2)

            content = await self.page.content()
            email_pattern = r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"
            emails = re.findall(email_pattern, content)

            business_emails = [e for e in emails if not any(
                x in e.lower() for x in ["gmail", "yahoo", "hotmail", "outlook", "example"]
            )]
            return business_emails[0] if business_emails else (emails[0] if emails else None)
        except Exception:
            return None

    def _extract_domain(self, url: str) -> Optional[str]:
        try:
            from urllib.parse import urlparse
            return urlparse(url).netloc.replace("www.", "")
        except Exception:
            return None

    async def enrich(self, lead: RawLead) -> RawLead:
        if lead.website and not lead.email:
            lead.email = await self._find_email(lead.company or "", lead.website)
        return lead


ScraperRegistry.register("google_maps", GoogleMapsScraper())