from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from leadprospector.database import get_session
from leadprospector.database.models import KnowledgeEntry
from leadprospector.config import settings


class KnowledgeBase:
    def __init__(self, session: AsyncSession = None):
        self.session = session

    async def _get_session(self) -> AsyncSession:
        if self.session:
            return self.session
        async with get_session() as session:
            return session

    async def add_entry(self, category: str, title: str, content: str, source: str = None, tags: list = None) -> KnowledgeEntry:
        session = await self._get_session()
        entry = KnowledgeEntry(
            category=category,
            title=title,
            content=content,
            source=source,
            tags=tags or [],
        )
        session.add(entry)
        await session.flush()
        await session.refresh(entry)
        return entry

    async def search(self, query: str, category: str = None, limit: int = 5) -> list[KnowledgeEntry]:
        session = await self._get_session()
        stmt = select(KnowledgeEntry).where(KnowledgeEntry.is_active == True)

        if category:
            stmt = stmt.where(KnowledgeEntry.category == category)

        stmt = stmt.where(
            KnowledgeEntry.title.ilike(f"%{query}%") |
            KnowledgeEntry.content.ilike(f"%{query}%") |
            KnowledgeEntry.tags.op("@>")([query])
        )

        stmt = stmt.limit(limit)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_category(self, category: str, limit: int = 20) -> list[KnowledgeEntry]:
        session = await self._get_session()
        result = await session.execute(
            select(KnowledgeEntry)
            .where(KnowledgeEntry.category == category, KnowledgeEntry.is_active == True)
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_context_for_lead(self, lead_data: dict, max_tokens: int = 2000) -> str:
        queries = [
            lead_data.get("industry", ""),
            lead_data.get("title", ""),
            lead_data.get("company_size", ""),
        ]

        context_parts = []
        total_tokens = 0

        for query in queries:
            if not query:
                continue
            entries = await self.search(query, limit=3)
            for entry in entries:
                entry_text = f"[{entry.category}] {entry.title}: {entry.content}"
                entry_tokens = len(entry_text.split()) * 1.3
                if total_tokens + entry_tokens > max_tokens:
                    break
                context_parts.append(entry_text)
                total_tokens += entry_tokens

        return "\n\n".join(context_parts)


DEFAULT_KNOWLEDGE = [
    {
        "category": "product",
        "title": "Product Overview",
        "content": "LeadProspector is an AI-powered autonomous lead generation agent that finds, qualifies, and engages prospects via WhatsApp and email. It automates 90% of the prospecting process.",
    },
    {
        "category": "product",
        "title": "Key Features",
        "content": "Automated lead discovery from Google Maps, LinkedIn, and APIs. AI-powered qualification against ICP. Multi-channel outreach (WhatsApp primary, email backup). Conversation management with objection handling. CRM integration with HubSpot and Pipedrive.",
    },
    {
        "category": "pricing",
        "title": "Pricing Tiers",
        "content": "Low-ticket: $297/month - Automated discovery + WhatsApp outreach for up to 500 leads/month. High-ticket: $5,000/month - Full automation + dedicated support + custom integrations + 5,000 leads/month.",
    },
    {
        "category": "objection",
        "title": "Price Objection",
        "content": "Most clients see ROI in 30-60 days. The $297 plan pays for itself with just 1-2 closed deals. We can do a pilot for 2 weeks to prove value.",
    },
    {
        "category": "objection",
        "title": "Time Objection",
        "content": "Setup takes 30 minutes. The agent runs autonomously after that. You only spend time on qualified calls. We handle all the prospecting grunt work.",
    },
    {
        "category": "objection",
        "title": "Competitor Objection",
        "content": "Unlike Apollo/ZoomInfo which just give you data, we actually engage and qualify leads for you. Unlike generic chatbots, we have sales-trained AI with your specific product knowledge.",
    },
    {
        "category": "case_study",
        "title": "SaaS Company - 3x Meetings",
        "content": "B2B SaaS company in HR tech used LeadProspector for 3 months. Generated 150 qualified leads, booked 45 demos, closed 12 deals worth $180k ARR. 3x increase vs manual outreach.",
    },
    {
        "category": "case_study",
        "title": "Agency - 10 Hours Saved/Week",
        "content": "Marketing agency automated their client prospecting. Saved 10+ hours/week per SDR. Increased qualified pipeline by 40%. Now managing 5x more prospects with same team.",
    },
    {
        "category": "faq",
        "title": "WhatsApp Compliance",
        "content": "We use WhatsApp Business API with approved templates for initial outreach. All contacts have opt-out option. We respect rate limits and business hours. LGPD/GDPR compliant.",
    },
    {
        "category": "faq",
        "title": "Data Sources",
        "content": "We combine Google Maps for local businesses, LinkedIn for B2B, and premium APIs (Apollo, Hunter, Clearbit) for verified contacts. All data is enriched and verified before outreach.",
    },
]


async def seed_knowledge_base():
    async with get_session() as session:
        kb = KnowledgeBase(session)
        for entry in DEFAULT_KNOWLEDGE:
            existing = await kb.search(entry["title"], category=entry["category"], limit=1)
            if not existing:
                await kb.add_entry(**entry)
        logger.info("Knowledge base seeded")


knowledge_base = KnowledgeBase()