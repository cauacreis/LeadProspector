from typing import Optional, Callable
from datetime import datetime, timedelta
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.cron import CronTrigger
from loguru import logger

from leadprospector.config import settings
from leadprospector.database import get_session
from leadprospector.database.models import Lead, LeadStatus
from leadprospector.discovery import discover_leads, ScraperRegistry
from leadprospector.qualification import qualify_lead, enrich_lead
from leadprospector.conversation import conversation_engine
from leadprospector.channels.whatsapp import whatsapp_manager, session_manager
from leadprospector.crm import PipelineManager


class LeadProspectorScheduler:
    def __init__(self):
        self.scheduler = AsyncIOScheduler()
        self.running = False

    def start(self):
        if self.running:
            return

        self.scheduler.add_job(
            self.discovery_job,
            IntervalTrigger(hours=settings.scheduler.discovery_interval_hours),
            id="discovery",
            name="Lead Discovery",
            replace_existing=True,
        )

        self.scheduler.add_job(
            self.qualification_job,
            IntervalTrigger(hours=settings.scheduler.qualification_interval_hours),
            id="qualification",
            name="Lead Qualification",
            replace_existing=True,
        )

        self.scheduler.add_job(
            self.followup_job,
            IntervalTrigger(minutes=settings.scheduler.followup_interval_minutes),
            id="followup",
            name="Follow-up Messages",
            replace_existing=True,
        )

        self.scheduler.add_job(
            self.cleanup_job,
            IntervalTrigger(hours=settings.scheduler.cleanup_interval_hours),
            id="cleanup",
            name="Data Cleanup",
            replace_existing=True,
        )

        self.scheduler.start()
        self.running = True
        logger.info("Scheduler started")

    def stop(self):
        if self.running:
            self.scheduler.shutdown()
            self.running = False
            logger.info("Scheduler stopped")

    async def discovery_job(self):
        logger.info("Running discovery job...")
        try:
            async with get_session() as session:
                pipeline = PipelineManager(session)

                for source_name in settings.discovery.sources:
                    scraper = ScraperRegistry.get(source_name)
                    if not scraper:
                        continue

                    for keyword in settings.discovery.google_maps_keywords or ["SaaS companies"]:
                        if not scraper.can_scrape(10):
                            break

                        leads = await scraper.search(keyword, limit=10)
                        for raw_lead in leads:
                            existing = await session.execute(
                                select(Lead).where(Lead.email == raw_lead.email) if raw_lead.email else select(Lead).where(Lead.phone == raw_lead.phone)
                            )
                            if existing.scalar_one_or_none():
                                continue

                            lead_data = {
                                "source": raw_lead.source,
                                "source_id": raw_lead.source_id,
                                "email": raw_lead.email,
                                "phone": raw_lead.phone,
                                "whatsapp": raw_lead.whatsapp,
                                "linkedin_url": raw_lead.linkedin_url,
                                "first_name": raw_lead.first_name,
                                "last_name": raw_lead.last_name,
                                "full_name": raw_lead.full_name,
                                "title": raw_lead.title,
                                "company": raw_lead.company,
                                "company_domain": raw_lead.company_domain,
                                "industry": raw_lead.industry,
                                "company_size": raw_lead.company_size,
                                "location": raw_lead.location,
                                "country": raw_lead.country,
                                "raw_data": raw_lead.raw_data,
                            }
                            await pipeline.create_lead(lead_data)

            logger.info("Discovery job completed")
        except Exception as e:
            logger.error(f"Discovery job failed: {e}")

    async def qualification_job(self):
        logger.info("Running qualification job...")
        try:
            async with get_session() as session:
                pipeline = PipelineManager(session)
                leads = await pipeline.get_leads_by_status(LeadStatus.NEW, limit=50)

                for lead in leads:
                    raw_lead = type('RawLead', (), {
                        'email': lead.email,
                        'phone': lead.phone,
                        'whatsapp': lead.whatsapp,
                        'first_name': lead.first_name,
                        'last_name': lead.last_name,
                        'full_name': lead.full_name,
                        'title': lead.title,
                        'company': lead.company,
                        'company_domain': lead.company_domain,
                        'industry': lead.industry,
                        'company_size': lead.company_size,
                        'location': lead.location,
                        'country': lead.country,
                        'raw_data': lead.raw_data,
                    })()

                    score, reasoning, details = await qualify_lead(raw_lead)

                    lead.icp_score = score
                    lead.qualification_notes = reasoning
                    lead.updated_at = datetime.utcnow()

                    if score >= settings.qualification.min_score:
                        lead.status = LeadStatus.QUALIFIED
                        await pipeline.schedule_followup(str(lead.id), days=0)
                    else:
                        lead.status = LeadStatus.LOST
                        lead.disqualification_reason = f"Low ICP score: {score}"

                await session.commit()
            logger.info("Qualification job completed")
        except Exception as e:
            logger.error(f"Qualification job failed: {e}")

    async def followup_job(self):
        if not self._is_working_hours():
            return

        logger.info("Running follow-up job...")
        try:
            async with get_session() as session:
                pipeline = PipelineManager(session)
                leads = await pipeline.get_leads_for_followup(limit=settings.conversation.max_daily_messages)

                for lead in leads:
                    await self._process_followup(lead, pipeline)

            logger.info("Follow-up job completed")
        except Exception as e:
            logger.error(f"Follow-up job failed: {e}")

    def _is_working_hours(self) -> bool:
        now = datetime.now()
        return settings.conversation.working_hours_start <= now.hour < settings.conversation.working_hours_end

    async def _process_followup(self, lead: Lead, pipeline: PipelineManager):
        from leadprospector.conversation.templates import get_template
        from leadprospector.database.models import ConversationStage, ChannelType

        conversation_result = await session.execute(
            select(Conversation).where(Conversation.lead_id == lead.id).order_by(Conversation.started_at.desc())
        )
        conversation = conversation_result.scalar_one_or_none()

        if not conversation:
            stage = ConversationStage.GREETING
        else:
            stage = conversation.current_stage

        template = get_template(stage, ChannelType.WHATSAPP)
        if not template:
            return

        variables = {
            "first_name": lead.first_name or "lá",
            "company": lead.company or "sua empresa",
            "title": lead.title or "sua posição",
            "product_name": settings.product.name,
            "product_description": settings.product.description,
            "low_ticket_price": settings.product.pricing_low_ticket,
            "high_ticket_price": settings.product.pricing_high_ticket,
            "value_props": "\n".join(f"• {v}" for v in settings.product.value_props),
        }

        message = template.format(**variables)

        sent = await session_manager.send_message(lead, message)

        if sent:
            lead.last_contact_at = datetime.utcnow()
            lead.conversation_count += 1
            next_interval = settings.conversation.followup_intervals_days[
                min(lead.conversation_count, len(settings.conversation.followup_intervals_days) - 1)
            ]
            await pipeline.schedule_followup(str(lead.id), days=next_interval)

    async def cleanup_job(self):
        logger.info("Running cleanup job...")
        try:
            async with get_session() as session:
                cutoff = datetime.utcnow() - timedelta(days=90)
                await session.execute(
                    Lead.__table__.delete().where(
                        and_(Lead.status == LeadStatus.LOST, Lead.updated_at < cutoff)
                    )
                )
                await session.commit()
            logger.info("Cleanup job completed")
        except Exception as e:
            logger.error(f"Cleanup job failed: {e}")


scheduler = LeadProspectorScheduler()