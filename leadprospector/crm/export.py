import csv
import json
from io import StringIO
from typing import Optional
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from leadprospector.database import get_session
from leadprospector.database.models import Lead, LeadStatus, Campaign, CampaignLead


class CRMExporter:
    def __init__(self, session: AsyncSession = None):
        self.session = session

    async def _get_session(self) -> AsyncSession:
        if self.session:
            return self.session
        async with get_session() as session:
            return session

    async def export_leads_csv(self, status: LeadStatus = None, campaign_id: str = None) -> str:
        session = await self._get_session()

        query = select(Lead)
        if status:
            query = query.where(Lead.status == status)
        if campaign_id:
            query = query.join(CampaignLead, CampaignLead.lead_id == Lead.id).where(CampaignLead.campaign_id == campaign_id)

        query = query.order_by(Lead.created_at.desc())
        result = await session.execute(query)
        leads = result.scalars().all()

        output = StringIO()
        writer = csv.writer(output)

        writer.writerow([
            "id", "status", "source", "email", "phone", "whatsapp", "linkedin_url",
            "first_name", "last_name", "title", "company", "company_domain",
            "industry", "company_size", "location", "country",
            "icp_score", "intent_score", "qualification_notes",
            "created_at", "updated_at", "last_contact_at", "next_followup_at"
        ])

        for lead in leads:
            writer.writerow([
                str(lead.id), lead.status.value, lead.source.value,
                lead.email or "", lead.phone or "", lead.whatsapp or "", lead.linkedin_url or "",
                lead.first_name or "", lead.last_name or "", lead.title or "", lead.company or "",
                lead.company_domain or "", lead.industry or "", lead.company_size or "",
                lead.location or "", lead.country or "",
                lead.icp_score or "", lead.intent_score or "", lead.qualification_notes or "",
                lead.created_at.isoformat() if lead.created_at else "",
                lead.updated_at.isoformat() if lead.updated_at else "",
                lead.last_contact_at.isoformat() if lead.last_contact_at else "",
                lead.next_followup_at.isoformat() if lead.next_followup_at else "",
            ])

        return output.getvalue()

    async def export_leads_json(self, status: LeadStatus = None, campaign_id: str = None) -> str:
        session = await self._get_session()

        query = select(Lead)
        if status:
            query = query.where(Lead.status == status)
        if campaign_id:
            query = query.join(CampaignLead, CampaignLead.lead_id == Lead.id).where(CampaignLead.campaign_id == campaign_id)

        query = query.order_by(Lead.created_at.desc())
        result = await session.execute(query)
        leads = result.scalars().all()

        data = []
        for lead in leads:
            data.append({
                "id": str(lead.id),
                "status": lead.status.value,
                "source": lead.source.value,
                "contact": {
                    "email": lead.email,
                    "phone": lead.phone,
                    "whatsapp": lead.whatsapp,
                    "linkedin": lead.linkedin_url,
                },
                "person": {
                    "first_name": lead.first_name,
                    "last_name": lead.last_name,
                    "title": lead.title,
                },
                "company": {
                    "name": lead.company,
                    "domain": lead.company_domain,
                    "industry": lead.industry,
                    "size": lead.company_size,
                    "location": lead.location,
                    "country": lead.country,
                },
                "scores": {
                    "icp": lead.icp_score,
                    "intent": lead.intent_score,
                },
                "notes": lead.qualification_notes,
                "timestamps": {
                    "created": lead.created_at.isoformat() if lead.created_at else None,
                    "updated": lead.updated_at.isoformat() if lead.updated_at else None,
                    "last_contact": lead.last_contact_at.isoformat() if lead.last_contact_at else None,
                    "next_followup": lead.next_followup_at.isoformat() if lead.next_followup_at else None,
                },
            })

        return json.dumps(data, indent=2, ensure_ascii=False)

    async def export_for_instantly(self, status: LeadStatus = None) -> str:
        session = await self._get_session()

        query = select(Lead).where(Lead.email.isnot(None))
        if status:
            query = query.where(Lead.status == status)

        result = await session.execute(query)
        leads = result.scalars().all()

        output = StringIO()
        writer = csv.writer(output)

        writer.writerow(["email", "first_name", "last_name", "company", "title", "website", "linkedin_url", "custom_icp_score", "custom_intent_score"])

        for lead in leads:
            writer.writerow([
                lead.email,
                lead.first_name or "",
                lead.last_name or "",
                lead.company or "",
                lead.title or "",
                lead.company_domain or "",
                lead.linkedin_url or "",
                lead.icp_score or "",
                lead.intent_score or "",
            ])

        return output.getvalue()

    async def export_for_smartlead(self, status: LeadStatus = None) -> str:
        return await self.export_for_instantly(status)


async def export_leads(format: str = "csv", **kwargs) -> str:
    async with get_session() as session:
        exporter = CRMExporter(session)
        if format == "csv":
            return await exporter.export_leads_csv(**kwargs)
        elif format == "json":
            return await exporter.export_leads_json(**kwargs)
        elif format == "instantly":
            return await exporter.export_for_instantly(**kwargs)
        elif format == "smartlead":
            return await exporter.export_for_smartlead(**kwargs)
        else:
            raise ValueError(f"Unknown format: {format}")