from contextlib import asynccontextmanager
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from leadprospector.config import settings
from leadprospector.database import init_db, close_db, get_db
from leadprospector.database.models import (
    Lead, LeadStatus, LeadSource, Campaign, CampaignLead,
    Conversation, ConversationStage, ChannelType,
    Message, MessageDirection, Activity, Template, KnowledgeEntry
)
from leadprospector.discovery import discover_leads, ScraperRegistry
from leadprospector.qualification import qualify_lead, enrich_lead
from leadprospector.conversation import conversation_engine
from leadprospector.channels.whatsapp import session_manager
from leadprospector.crm import PipelineManager, create_pipeline_manager
from leadprospector.analytics import get_analytics
from leadprospector.knowledge import seed_knowledge_base


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await seed_knowledge_base()
    yield
    await close_db()


app = FastAPI(
    title="LeadProspector API",
    description="Autonomous AI agent for lead generation and conversion",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class LeadCreate(BaseModel):
    source: str = "manual"
    email: Optional[str] = None
    phone: Optional[str] = None
    whatsapp: Optional[str] = None
    linkedin_url: Optional[str] = None
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    full_name: Optional[str] = None
    title: Optional[str] = None
    company: Optional[str] = None
    company_domain: Optional[str] = None
    industry: Optional[str] = None
    company_size: Optional[str] = None
    location: Optional[str] = None
    country: Optional[str] = None
    raw_data: Optional[dict] = None


class LeadUpdate(BaseModel):
    status: Optional[str] = None
    icp_score: Optional[float] = None
    intent_score: Optional[float] = None
    qualification_notes: Optional[str] = None
    disqualification_reason: Optional[str] = None


class LeadResponse(BaseModel):
    id: str
    status: str
    source: str
    email: Optional[str]
    phone: Optional[str]
    whatsapp: Optional[str]
    first_name: Optional[str]
    last_name: Optional[str]
    title: Optional[str]
    company: Optional[str]
    company_domain: Optional[str]
    industry: Optional[str]
    company_size: Optional[str]
    location: Optional[str]
    country: Optional[str]
    icp_score: Optional[float]
    intent_score: Optional[float]
    qualification_notes: Optional[str]
    created_at: str
    updated_at: str

    class Config:
        from_attributes = True


class DiscoverRequest(BaseModel):
    query: str
    sources: List[str] = ["google_maps"]
    limit: int = 10
    save: bool = False


class QualifyRequest(BaseModel):
    lead_id: Optional[str] = None
    all_new: bool = False
    min_score: int = 70


class OutreachRequest(BaseModel):
    lead_id: Optional[str] = None
    campaign: Optional[str] = None
    channel: str = "whatsapp"
    template: str = "cold_opener_v1"
    max_leads: int = 10


@app.get("/api/health")
async def health():
    return {"status": "healthy", "version": "0.1.0"}


@app.post("/api/leads", response_model=LeadResponse)
async def create_lead(lead: LeadCreate, db: AsyncSession = Depends(get_db)):
    pipeline = PipelineManager(db)
    new_lead = await pipeline.create_lead(lead.model_dump())
    return new_lead


@app.get("/api/leads", response_model=List[LeadResponse])
async def list_leads(
    status: Optional[str] = None,
    limit: int = Query(50, le=200),
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    pipeline = PipelineManager(db)
    lead_status = LeadStatus(status) if status else None
    leads = await pipeline.get_leads_by_status(lead_status, limit=limit) if lead_status else []

    result = await db.execute(
        select(Lead).offset(offset).limit(limit).order_by(Lead.created_at.desc())
    )
    all_leads = list(result.scalars().all())

    if lead_status:
        all_leads = [l for l in all_leads if l.status == lead_status]

    return all_leads


@app.get("/api/leads/{lead_id}", response_model=LeadResponse)
async def get_lead(lead_id: str, db: AsyncSession = Depends(get_db)):
    pipeline = PipelineManager(db)
    lead = await pipeline.get_lead(lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")
    return lead


@app.patch("/api/leads/{lead_id}", response_model=LeadResponse)
async def update_lead(lead_id: str, update: LeadUpdate, db: AsyncSession = Depends(get_db)):
    pipeline = PipelineManager(db)
    lead = await pipeline.get_lead(lead_id)
    if not lead:
        raise HTTPException(404, "Lead not found")

    update_data = update.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        if field == "status" and value:
            value = LeadStatus(value)
        setattr(lead, field, value)

    lead.updated_at = func.now()
    await db.commit()
    await db.refresh(lead)
    return lead


@app.post("/api/discover")
async def discover(request: DiscoverRequest):
    leads = await discover_leads(request.query, request.sources, request.limit)

    if request.save:
        await init_db()
        async with create_pipeline_manager() as pipeline:
            for raw_lead in leads:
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

    return {"leads_found": len(leads), "leads": leads}


@app.post("/api/qualify")
async def qualify(request: QualifyRequest, db: AsyncSession = Depends(get_db)):
    pipeline = PipelineManager(db)

    if request.lead_id:
        lead = await pipeline.get_lead(request.lead_id)
        if not lead:
            raise HTTPException(404, "Lead not found")
        leads = [lead]
    elif request.all_new:
        leads = await pipeline.get_leads_by_status(LeadStatus.NEW, limit=100)
    else:
        raise HTTPException(400, "Specify lead_id or all_new=true")

    results = []
    for lead in leads:
        raw_lead = type('RawLead', (), {
            'email': lead.email, 'phone': lead.phone, 'whatsapp': lead.whatsapp,
            'first_name': lead.first_name, 'last_name': lead.last_name,
            'full_name': lead.full_name, 'title': lead.title, 'company': lead.company,
            'company_domain': lead.company_domain, 'industry': lead.industry,
            'company_size': lead.company_size, 'location': lead.location,
            'country': lead.country, 'raw_data': lead.raw_data,
        })()

        score, reasoning, details = await qualify_lead(raw_lead)

        lead.icp_score = score
        lead.qualification_notes = reasoning

        if score >= request.min_score:
            lead.status = LeadStatus.QUALIFIED
        else:
            lead.status = LeadStatus.LOST
            lead.disqualification_reason = f"Low ICP score: {score}"

        results.append({
            "lead_id": str(lead.id),
            "score": score,
            "status": lead.status.value,
            "reasoning": reasoning,
        })

    await db.commit()
    return {"qualified": len([r for r in results if r["score"] >= request.min_score]), "results": results}


@app.post("/api/outreach")
async def outreach(request: OutreachRequest, db: AsyncSession = Depends(get_db)):
    pipeline = PipelineManager(db)

    if request.lead_id:
        lead = await pipeline.get_lead(request.lead_id)
        if not lead:
            raise HTTPException(404, "Lead not found")
        leads = [lead]
    else:
        leads = await pipeline.get_leads_by_status(LeadStatus.QUALIFIED, limit=request.max_leads)

    if not leads:
        raise HTTPException(404, "No qualified leads found")

    await session_manager.whatsapp_manager.start()

    results = []
    for lead in leads:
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

        sent = await session_manager.send_message(lead, request.template, variables)

        if sent:
            lead.status = LeadStatus.CONTACTED
            lead.last_contact_at = func.now()
            lead.conversation_count += 1

        results.append({
            "lead_id": str(lead.id),
            "sent": sent,
        })

    await db.commit()
    return {"sent": sum(1 for r in results if r["sent"]), "results": results}


@app.get("/api/analytics")
async def analytics(days: int = Query(30, ge=1, le=365)):
    return await get_analytics(days)


@app.get("/api/stats")
async def stats(db: AsyncSession = Depends(get_db)):
    total = await db.execute(select(func.count(Lead.id)))
    by_status = {}
    for status in LeadStatus:
        count = await db.execute(select(func.count(Lead.id)).where(Lead.status == status))
        by_status[status.value] = count.scalar() or 0

    return {
        "total_leads": total.scalar() or 0,
        "by_status": by_status,
    }


@app.post("/api/webhook/whatsapp")
async def whatsapp_webhook(payload: dict):
    from_number = payload.get("from")
    text = payload.get("text")
    message_id = payload.get("message_id")

    if not from_number or not text:
        raise HTTPException(400, "Missing from or text")

    phone = from_number.replace("@s.whatsapp.net", "").replace("@c.us", "")

    async with get_db() as db:
        pipeline = PipelineManager(db)

        result = await db.execute(
            select(Lead).where(
                (Lead.whatsapp == phone) | (Lead.phone == phone)
            )
        )
        lead = result.scalar_one_or_none()

        if not lead:
            lead = Lead(
                source=LeadSource.MANUAL,
                whatsapp=phone,
                phone=phone,
                status=LeadStatus.NEW,
            )
            db.add(lead)
            await db.flush()

        conversation_result = await db.execute(
            select(Conversation)
            .where(Conversation.lead_id == lead.id)
            .order_by(Conversation.started_at.desc())
        )
        conversation = conversation_result.scalar_one_or_none()

        if not conversation:
            conversation = Conversation(
                lead_id=lead.id,
                channel=ChannelType.WHATSAPP,
                channel_thread_id=from_number,
            )
            db.add(conversation)
            await db.flush()

        from leadprospector.database.models import Message, MessageDirection
        import uuid

        inbound_msg = Message(
            id=uuid.uuid4(),
            conversation_id=conversation.id,
            lead_id=lead.id,
            channel=ChannelType.WHATSAPP,
            direction=MessageDirection.INBOUND,
            content=text,
            external_id=message_id,
        )
        db.add(inbound_msg)

        context = conversation_engine.get_or_create_context(lead, str(conversation.id), ChannelType.WHATSAPP)
        response, new_stage = await conversation_engine.process_message(context, text)

        outbound_msg = Message(
            id=uuid.uuid4(),
            conversation_id=conversation.id,
            lead_id=lead.id,
            channel=ChannelType.WHATSAPP,
            direction=MessageDirection.OUTBOUND,
            content=response,
            ai_generated=True,
        )
        db.add(outbound_msg)

        conversation.current_stage = new_stage
        conversation.last_message_at = func.now()

        await session_manager.send_message(lead, response)

        await db.commit()

    return {"status": "ok", "response": response}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)