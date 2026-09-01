from typing import Optional
from datetime import datetime
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from leadprospector.database import get_session
from leadprospector.database.models import Lead, LeadStatus, Campaign, CampaignLead, Conversation, ConversationStage, ChannelType, Activity


class PipelineManager:
    def __init__(self, session: AsyncSession = None):
        self.session = session

    async def _get_session(self) -> AsyncSession:
        if self.session:
            return self.session
        async with get_session() as session:
            return session

    async def create_lead(self, lead_data: dict) -> Lead:
        session = await self._get_session()
        lead = Lead(**lead_data)
        session.add(lead)
        await session.flush()
        await session.refresh(lead)
        return lead

    async def get_lead(self, lead_id: str) -> Optional[Lead]:
        session = await self._get_session()
        result = await session.execute(select(Lead).where(Lead.id == lead_id))
        return result.scalar_one_or_none()

    async def get_leads_by_status(self, status: LeadStatus, limit: int = 100) -> list[Lead]:
        session = await self._get_session()
        result = await session.execute(
            select(Lead)
            .where(Lead.status == status)
            .order_by(Lead.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def get_leads_for_followup(self, limit: int = 50) -> list[Lead]:
        session = await self._get_session()
        now = datetime.utcnow()
        result = await session.execute(
            select(Lead)
            .where(Lead.next_followup_at <= now)
            .where(Lead.status.in_([
                LeadStatus.NEW,
                LeadStatus.CONTACTED,
                LeadStatus.REPLIED,
                LeadStatus.QUALIFIED,
            ]))
            .order_by(Lead.next_followup_at.asc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def update_lead_status(self, lead_id: str, status: LeadStatus, notes: str = None) -> bool:
        session = await self._get_session()
        lead = await self.get_lead(lead_id)
        if not lead:
            return False

        old_status = lead.status
        lead.status = status
        lead.updated_at = datetime.utcnow()

        if notes:
            lead.qualification_notes = (lead.qualification_notes or "") + f"\n[{datetime.utcnow()}] {notes}"

        await self._log_activity(lead_id, "status_change", f"Status changed: {old_status} → {status}", {"old": old_status.value, "new": status.value})

        return True

    async def advance_stage(self, lead_id: str, new_stage: ConversationStage) -> bool:
        session = await self._get_session()
        result = await session.execute(
            select(Conversation).where(Conversation.lead_id == lead_id).order_by(Conversation.started_at.desc())
        )
        conversation = result.scalar_one_or_none()

        if not conversation:
            return False

        old_stage = conversation.current_stage
        conversation.current_stage = new_stage
        conversation.last_message_at = datetime.utcnow()
        conversation.updated_at = datetime.utcnow()

        if new_stage in [ConversationStage.DEMO_SCHEDULED, ConversationStage.DEMO_COMPLETED]:
            await self.update_lead_status(lead_id, LeadStatus.DEMO_SCHEDULED)
        elif new_stage == ConversationStage.PROPOSAL_SENT:
            await self.update_lead_status(lead_id, LeadStatus.PROPOSAL_SENT)
        elif new_stage == ConversationStage.NEGOTIATION:
            await self.update_lead_status(lead_id, LeadStatus.NEGOTIATION)
        elif new_stage == ConversationStage.CLOSED_WON:
            await self.update_lead_status(lead_id, LeadStatus.WON)
        elif new_stage == ConversationStage.CLOSED_LOST:
            await self.update_lead_status(lead_id, LeadStatus.LOST)

        await self._log_activity(lead_id, "stage_advance", f"Stage: {old_stage} → {new_stage}")

        return True

    async def schedule_followup(self, lead_id: str, days: int = 1) -> bool:
        session = await self._get_session()
        from datetime import timedelta
        followup_at = datetime.utcnow() + timedelta(days=days)

        await session.execute(
            update(Lead)
            .where(Lead.id == lead_id)
            .values(next_followup_at=followup_at)
        )
        return True

    async def add_to_campaign(self, campaign_id: str, lead_id: str) -> CampaignLead:
        session = await self._get_session()
        campaign_lead = CampaignLead(campaign_id=campaign_id, lead_id=lead_id)
        session.add(campaign_lead)
        await session.flush()
        return campaign_lead

    async def get_campaign_leads(self, campaign_id: str, status: str = None) -> list[CampaignLead]:
        session = await self._get_session()
        query = select(CampaignLead).where(CampaignLead.campaign_id == campaign_id)
        if status:
            query = query.where(CampaignLead.status == status)
        result = await session.execute(query)
        return list(result.scalars().all())

    async def log_message(self, conversation_id: str, lead_id: str, channel: ChannelType,
                         direction: str, content: str, **kwargs) -> bool:
        session = await self._get_session()
        from leadprospector.database.models import Message, MessageDirection
        from uuid import uuid4

        message = Message(
            id=uuid4(),
            conversation_id=conversation_id,
            lead_id=lead_id,
            channel=channel,
            direction=MessageDirection(direction),
            content=content,
            **kwargs
        )
        session.add(message)
        return True

    async def _log_activity(self, lead_id: str, type: str, title: str, metadata: dict = None):
        session = await self._get_session()
        from leadprospector.database.models import Activity
        from uuid import uuid4

        activity = Activity(
            id=uuid4(),
            lead_id=lead_id,
            type=type,
            title=title,
            metadata=metadata or {},
        )
        session.add(activity)

    async def get_pipeline_stats(self) -> dict:
        session = await self._get_session()
        from sqlalchemy import func

        stats = {}
        for status in LeadStatus:
            result = await session.execute(
                select(func.count(Lead.id)).where(Lead.status == status)
            )
            stats[status.value] = result.scalar() or 0

        result = await session.execute(select(func.count(Lead.id)))
        stats['total'] = result.scalar() or 0

        return stats


async def create_pipeline_manager() -> PipelineManager:
    async with get_session() as session:
        return PipelineManager(session)