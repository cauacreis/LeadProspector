import re
from typing import Optional
from urllib.parse import urljoin, urlparse
import httpx
from selectolax.parser import HTMLParser
from loguru import logger

from leadprospector.discovery.base import BaseScraper, RawLead, ScraperRegistry


class WebsiteCrawler(BaseScraper):
    def __init__(self, config: dict = None):
        super().__init__(config)
        self.timeout = config.get("timeout", 15) if config else 15
        self.max_pages = config.get("max_pages", 5) if config else 5

    async def search(self, query: str, limit: int = 10) -> list[RawLead]:
        return []

    async def crawl(self, url: str) -> Optional[RawLead]:
        if not url.startswith(("http://", "https://")):
            url = f"https://{url}"

        parsed = urlparse(url)
        domain = parsed.netloc.replace("www.", "")

        visited = set()
        to_visit = [url]
        emails = set()
        phones = set()
        social = {}

        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            while to_visit and len(visited) < self.max_pages:
                current = to_visit.pop(0)
                if current in visited:
                    continue
                visited.add(current)

                try:
                    resp = await client.get(current)
                    if resp.status_code != 200:
                        continue

                    html = HTMLParser(resp.text)

                    page_emails = self._extract_emails(resp.text)
                    emails.update(page_emails)

                    page_phones = self._extract_phones(resp.text)
                    phones.update(page_phones)

                    page_social = self._extract_social(resp.text)
                    social.update(page_social)

                    if len(visited) < self.max_pages:
                        links = self._extract_internal_links(html, domain)
                        for link in links:
                            if link not in visited and link not in to_visit:
                                to_visit.append(link)

                except Exception as e:
                    logger.warning(f"Failed to crawl {current}: {e}")

        business_emails = [e for e in emails if not self._is_personal_email(e)]
        primary_email = business_emails[0] if business_emails else (list(emails)[0] if emails else None)

        return RawLead(
            source="website",
            source_id=domain,
            email=primary_email,
            phone=list(phones)[0] if phones else None,
            company_domain=domain,
            linkedin_url=social.get("linkedin"),
            raw_data={
                "emails": list(emails),
                "phones": list(phones),
                "social": social,
                "pages_crawled": len(visited),
            },
        )

    def _extract_emails(self, text: str) -> set[str]:
        pattern = r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}"
        return set(re.findall(pattern, text))

    def _extract_phones(self, text: str) -> set[str]:
        patterns = [
            r"\+?55\s?\(?\d{2}\)?\s?\d{4,5}-?\d{4}",
            r"\(\d{2}\)\s?\d{4,5}-?\d{4}",
            r"\d{4,5}-?\d{4}",
        ]
        phones = set()
        for pattern in patterns:
            phones.update(re.findall(pattern, text))
        return phones

    def _extract_social(self, text: str) -> dict:
        social = {}
        patterns = {
            "linkedin": r"linkedin\.com/(?:in|company)/([a-zA-Z0-9\-_]+)",
            "twitter": r"twitter\.com/([a-zA-Z0-9_]+)",
            "instagram": r"instagram\.com/([a-zA-Z0-9_]+)",
            "facebook": r"facebook\.com/([a-zA-Z0-9_\.]+)",
        }
        for platform, pattern in patterns.items():
            matches = re.findall(pattern, text)
            if matches:
                social[platform] = matches[0]
        return social

    def _extract_internal_links(self, html: HTMLParser, domain: str) -> list[str]:
        links = []
        for a in html.css("a[href]"):
            href = a.attributes.get("href", "")
            if not href:
                continue
            full_url = urljoin(f"https://{domain}", href)
            parsed = urlparse(full_url)
            if parsed.netloc.replace("www.", "") == domain:
                if not any(skip in full_url for skip in [".pdf", ".jpg", ".png", "#", "mailto:", "tel:"]):
                    links.append(full_url)
        return list(set(links))[:20]

    def _is_personal_email(self, email: str) -> bool:
        personal_domains = [
            "gmail.com", "yahoo.com", "hotmail.com", "outlook.com",
            "live.com", "icloud.com", "protonmail.com", "aol.com",
            "example.com", "test.com", "localhost"
        ]
        domain = email.split("@")[-1].lower()
        return domain in personal_domains

    async def enrich(self, lead: RawLead) -> RawLead:
        if lead.company_domain and not lead.email:
            crawled = await self.crawl(f"https://{lead.company_domain}")
            if crawled:
                lead.email = crawled.email
                lead.phone = lead.phone or crawled.phone
                lead.linkedin_url = lead.linkedin_url or crawled.linkedin_url
                lead.raw_data = {**(lead.raw_data or {}), **(crawled.raw_data or {})}
        return lead


ScraperRegistry.register("website", WebsiteCrawler())