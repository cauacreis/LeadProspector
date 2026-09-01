from typing import Optional
from datetime import datetime, timedelta
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from leadprospector.database import get_session
from leadprospector.database.models import Lead, LeadStatus, Campaign, Message, MessageDirection, ChannelType, Conversation, ConversationStage


class AnalyticsManager:
    def __init__(self, session: AsyncSession = None):
        self.session = session

    async def _get_session(self) -> AsyncSession:
        if self.session:
            return self.session
        async with get_session() as session:
            return session

    async def get_overview(self, days: int = 30) -> dict:
        session = await self._get_session()
        since = datetime.utcnow() - timedelta(days=days)

        total_leads = await session.execute(select(func.count(Lead.id)))
        new_leads = await session.execute(select(func.count(Lead.id)).where(Lead.created_at >= since))

        status_counts = {}
        for status in LeadStatus:
            count = await session.execute(
                select(func.count(Lead.id)).where(Lead.status == status)
            )
            status_counts[status.value] = count.scalar() or 0

        replied_count = await session.execute(
            select(func.count(Lead.id)).where(Lead.status == LeadStatus.REPLIED)
        )
        qualified_count = await session.execute(
            select(func.count(Lead.id)).where(Lead.status == LeadStatus.QUALIFIED)
        )
        won_count = await session.execute(
            select(func.count(Lead.id)).where(Lead.status == LeadStatus.WON)
        )

        total = total_leads.scalar() or 1
        reply_rate = (replied_count.scalar() or 0) / total * 100
        qualification_rate = (qualified_count.scalar() or 0) / total * 100
        conversion_rate = (won_count.scalar() or 0) / total * 100

        return {
            "period_days": days,
            "total_leads": total_leads.scalar() or 0,
            "new_leads_period": new_leads.scalar() or 0,
            "by_status": status_counts,
            "reply_rate_pct": round(reply_rate, 2),
            "qualification_rate_pct": round(qualification_rate, 2),
            "conversion_rate_pct": round(conversion_rate, 2),
        }

    async def get_funnel(self, days: int = 30) -> dict:
        session = await self._get_session()
        since = datetime.utcnow() - timedelta(days=days)

        stages = [
            ("discovered", LeadStatus.NEW),
            ("contacted", LeadStatus.CONTACTED),
            ("replied", LeadStatus.REPLIED),
            ("qualified", LeadStatus.QUALIFIED),
            ("demo_scheduled", LeadStatus.DEMO_SCHEDULED),
            ("demo_completed", LeadStatus.DEMO_COMPLETED),
            ("proposal_sent", LeadStatus.PROPOSAL_SENT),
            ("negotiation", LeadStatus.NEGOTIATION),
            ("won", LeadStatus.WON),
            ("lost", LeadStatus.LOST),
        ]

        funnel = []
        for label, status in stages:
            count = await session.execute(
                select(func.count(Lead.id)).where(
                    and_(Lead.status == status, Lead.created_at >= since)
                )
            )
            funnel.append({"stage": label, "count": count.scalar() or 0})

        return {"funnel": funnel, "period_days": days}

    async def get_channel_performance(self, days: int = 30) -> dict:
        session = await self._get_session()
        since = datetime.utcnow() - timedelta(days=days)

        channels = {}
        for channel in ChannelType:
            sent = await session.execute(
                select(func.count(Message.id)).where(
                    and_(
                        Message.channel == channel,
                        Message.direction == MessageDirection.OUTBOUND,
                        Message.sent_at >= since,
                    )
                )
            )
            delivered = await session.execute(
                select(func.count(Message.id)).where(
                    and_(
                        Message.channel == channel,
                        Message.direction == MessageDirection.OUTBOUND,
                        Message.status == "delivered",
                        Message.sent_at >= since,
                    )
                )
            )
            read = await session.execute(
                select(func.count(Message.id)).where(
                    and_(
                        Message.channel == channel,
                        Message.direction == MessageDirection.OUTBOUND,
                        Message.read_at.isnot(None),
                        Message.sent_at >= since,
                    )
                )
            )
            replied = await session.execute(
                select(func.count(Message.id)).where(
                    and_(
                        Message.channel == channel,
                        Message.direction == MessageDirection.INBOUND,
                        Message.sent_at >= since,
                    )
                )
            )

            s = sent.scalar() or 0
            d = delivered.scalar() or 0
            r = read.scalar() or 0
            rep = replied.scalar() or 0

            channels[channel.value] = {
                "sent": s,
                "delivered": d,
                "read": r,
                "replied": rep,
                "delivery_rate": round(d / s * 100, 2) if s > 0 else 0,
                "read_rate": round(r / d * 100, 2) if d > 0 else 0,
                "reply_rate": round(rep / s * 100, 2) if s > 0 else 0,
            }

        return {"channels": channels, "period_days": days}

    async def get_template_performance(self, days: int = 30) -> dict:
        session = await self._get_session()
        since = datetime.utcnow() - timedelta(days=days)

        result = await session.execute(
            select(
                Message.template_name,
                func.count(Message.id).label("sent"),
                func.sum(func.cast(Message.read_at.isnot(None), func.Integer)).label("read"),
                func.count(func.nullif(Message.direction == MessageDirection.INBOUND, False)).label("replies"),
            )
            .where(
                and_(
                    Message.template_name.isnot(None),
                    Message.direction == MessageDirection.OUTBOUND,
                    Message.sent_at >= since,
                )
            )
            .group_by(Message.template_name)
        )

        templates = []
        for row in result:
            sent = row.sent or 0
            read = row.read or 0
            replies = row.replies or 0
            templates.append({
                "template": row.template_name,
                "sent": sent,
                "read_rate": round(read / sent * 100, 2) if sent > 0 else 0,
                "reply_rate": round(replies / sent * 100, 2) if sent > 0 else 0,
            })

        return {"templates": templates, "period_days": days}

    async def get_lead_sources(self, days: int = 30) -> dict:
        session = await self._get_session()
        since = datetime.utcnow() - timedelta(days=days)

        result = await session.execute(
            select(
                Lead.source,
                func.count(Lead.id).label("total"),
                func.sum(func.cast(Lead.status == LeadStatus.REPLIED, func.Integer)).label("replied"),
                func.sum(func.cast(Lead.status == LeadStatus.QUALIFIED, func.Integer)).label("qualified"),
                func.sum(func.cast(Lead.status == LeadStatus.WON, func.Integer)).label("won"),
            )
            .where(Lead.created_at >= since)
            .group_by(Lead.source)
        )

        sources = []
        for row in result:
            total = row.total or 0
            sources.append({
                "source": row.source.value,
                "total": total,
                "replied": row.replied or 0,
                "qualified": row.qualified or 0,
                "won": row.won or 0,
                "reply_rate": round((row.replied or 0) / total * 100, 2) if total > 0 else 0,
                "qualification_rate": round((row.qualified or 0) / total * 100, 2) if total > 0 else 0,
            })

        return {"sources": sources, "period_days": days}

    async def get_daily_activity(self, days: int = 30) -> dict:
        session = await self._get_session()
        since = datetime.utcnow() - timedelta(days=days)

        result = await session.execute(
            select(
                func.date(Message.sent_at).label("date"),
                func.count(Message.id).label("messages"),
                func.count(func.distinct(Message.lead_id)).label("leads_contacted"),
            )
            .where(
                and_(
                    Message.direction == MessageDirection.OUTBOUND,
                    Message.sent_at >= since,
                )
            )
            .group_by(func.date(Message.sent_at))
            .order_by(func.date(Message.sent_at))
        )

        activity = []
        for row in result:
            activity.append({
                "date": row.date.isoformat() if row.date else None,
                "messages_sent": row.messages or 0,
                "leads_contacted": row.leads_contacted or 0,
            })

        return {"daily_activity": activity, "period_days": days}


async def get_analytics(days: int = 30) -> dict:
    async with get_session() as session:
        manager = AnalyticsManager(session)
        return {
            "overview": await manager.get_overview(days),
            "funnel": await manager.get_funnel(days),
            "channels": await manager.get_channel_performance(days),
            "templates": await manager.get_template_performance(days),
            "sources": await manager.get_lead_sources(days),
            "daily": await manager.get_daily_activity(days),
        }