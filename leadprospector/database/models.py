from datetime import datetime
from enum import Enum as PyEnum
from typing import Optional
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Float, Boolean, ForeignKey, Enum, JSON, Index
)
from sqlalchemy.orm import relationship, declarative_base
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
import uuid

Base = declarative_base()


class LeadStatus(PyEnum):
    NEW = "new"
    CONTACTED = "contacted"
    REPLIED = "replied"
    QUALIFIED = "qualified"
    DEMO_SCHEDULED = "demo_scheduled"
    DEMO_COMPLETED = "demo_completed"
    PROPOSAL_SENT = "proposal_sent"
    NEGOTIATION = "negotiation"
    WON = "won"
    LOST = "lost"
    UNSUBSCRIBED = "unsubscribed"


class LeadSource(PyEnum):
    GOOGLE_MAPS = "google_maps"
    LINKEDIN = "linkedin"
    APOLLO = "apollo"
    HUNTER = "hunter"
    WEBSITE = "website"
    REFERRAL = "referral"
    MANUAL = "manual"


class ChannelType(PyEnum):
    WHATSAPP = "whatsapp"
    EMAIL = "email"
    LINKEDIN = "linkedin"
    SMS = "sms"


class MessageDirection(PyEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class ConversationStage(PyEnum):
    GREETING = "greeting"
    QUALIFICATION = "qualification"
    DISCOVERY = "discovery"
    VALUE_DEMO = "value_demo"
    OBJECTION_HANDLING = "objection_handling"
    CLOSING = "closing"
    HANDOFF = "handoff"
    CLOSED_WON = "closed_won"
    CLOSED_LOST = "closed_lost"


class Lead(Base):
    __tablename__ = "leads"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source = Column(Enum(LeadSource), nullable=False, default=LeadSource.MANUAL)
    source_id = Column(String(255), nullable=True)
    status = Column(Enum(LeadStatus), nullable=False, default=LeadStatus.NEW)

    email = Column(String(255), nullable=True, index=True)
    phone = Column(String(50), nullable=True, index=True)
    whatsapp = Column(String(50), nullable=True, index=True)
    linkedin_url = Column(String(500), nullable=True)

    first_name = Column(String(100), nullable=True)
    last_name = Column(String(100), nullable=True)
    full_name = Column(String(200), nullable=True)
    title = Column(String(200), nullable=True)
    company = Column(String(200), nullable=True, index=True)
    company_domain = Column(String(200), nullable=True)
    industry = Column(String(100), nullable=True)
    company_size = Column(String(50), nullable=True)
    location = Column(String(200), nullable=True)
    country = Column(String(2), nullable=True)

    raw_data = Column(JSON, nullable=True)
    enriched_data = Column(JSON, nullable=True)

    icp_score = Column(Float, nullable=True)
    intent_score = Column(Float, nullable=True)
    qualification_notes = Column(Text, nullable=True)
    disqualification_reason = Column(Text, nullable=True)

    assigned_to = Column(String(100), nullable=True)
    last_contact_at = Column(DateTime, nullable=True)
    next_followup_at = Column(DateTime, nullable=True, index=True)
    conversation_count = Column(Integer, default=0)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    conversations = relationship("Conversation", back_populates="lead", cascade="all, delete-orphan")
    messages = relationship("Message", back_populates="lead", cascade="all, delete-orphan")
    activities = relationship("Activity", back_populates="lead", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_leads_email_phone", "email", "phone"),
        Index("ix_leads_company_status", "company", "status"),
    )


class Campaign(Base):
    __tablename__ = "campaigns"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    product_config = Column(JSON, nullable=True)
    icp_config = Column(JSON, nullable=True)
    discovery_config = Column(JSON, nullable=True)
    conversation_config = Column(JSON, nullable=True)

    status = Column(String(50), default="draft")
    daily_limit = Column(Integer, default=50)
    total_leads_target = Column(Integer, default=100)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)

    leads = relationship("CampaignLead", back_populates="campaign", cascade="all, delete-orphan")


class CampaignLead(Base):
    __tablename__ = "campaign_leads"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    campaign_id = Column(PG_UUID(as_uuid=True), ForeignKey("campaigns.id"), nullable=False)
    lead_id = Column(PG_UUID(as_uuid=True), ForeignKey("leads.id"), nullable=False)
    status = Column(String(50), default="pending")
    added_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    contacted_at = Column(DateTime, nullable=True)

    campaign = relationship("Campaign", back_populates="leads")
    lead = relationship("Lead")


class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    lead_id = Column(PG_UUID(as_uuid=True), ForeignKey("leads.id"), nullable=False, index=True)
    channel = Column(Enum(ChannelType), nullable=False)
    channel_thread_id = Column(String(255), nullable=True)

    current_stage = Column(Enum(ConversationStage), default=ConversationStage.GREETING)
    stage_data = Column(JSON, nullable=True)
    state = Column(JSON, nullable=True)

    assigned_to = Column(String(100), default="agent")
    human_takeover = Column(Boolean, default=False)
    human_takeover_reason = Column(Text, nullable=True)
    outcome = Column(String(50), nullable=True)
    tags = Column(JSON, nullable=True)

    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    last_message_at = Column(DateTime, nullable=True)
    ended_at = Column(DateTime, nullable=True)

    lead = relationship("Lead", back_populates="conversations")
    messages = relationship("Message", back_populates="conversation", cascade="all, delete-orphan")


class Message(Base):
    __tablename__ = "messages"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id = Column(PG_UUID(as_uuid=True), ForeignKey("conversations.id"), nullable=False, index=True)
    lead_id = Column(PG_UUID(as_uuid=True), ForeignKey("leads.id"), nullable=False, index=True)
    channel = Column(Enum(ChannelType), nullable=False)

    direction = Column(Enum(MessageDirection), nullable=False)
    content = Column(Text, nullable=False)
    content_type = Column(String(50), default="text")
    media_url = Column(String(500), nullable=True)
    template_name = Column(String(100), nullable=True)
    template_params = Column(JSON, nullable=True)

    external_id = Column(String(255), nullable=True)
    status = Column(String(50), default="sent")
    error = Column(Text, nullable=True)

    ai_generated = Column(Boolean, default=False)
    ai_prompt = Column(Text, nullable=True)
    ai_model = Column(String(100), nullable=True)
    tokens_used = Column(Integer, nullable=True)

    sent_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    delivered_at = Column(DateTime, nullable=True)
    read_at = Column(DateTime, nullable=True)

    conversation = relationship("Conversation", back_populates="messages")
    lead = relationship("Lead", back_populates="messages")


class Activity(Base):
    __tablename__ = "activities"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    lead_id = Column(PG_UUID(as_uuid=True), ForeignKey("leads.id"), nullable=False, index=True)
    type = Column(String(50), nullable=False)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    metadata = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    lead = relationship("Lead", back_populates="activities")


class Template(Base):
    __tablename__ = "templates"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(100), unique=True, nullable=False)
    channel = Column(Enum(ChannelType), nullable=False)
    stage = Column(Enum(ConversationStage), nullable=True)
    subject = Column(String(200), nullable=True)
    content = Column(Text, nullable=False)
    variables = Column(JSON, nullable=True)
    language = Column(String(10), default="pt-BR")
    is_active = Column(Boolean, default=True)
    usage_count = Column(Integer, default=0)
    conversion_rate = Column(Float, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class KnowledgeEntry(Base):
    __tablename__ = "knowledge_entries"

    id = Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    category = Column(String(50), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    content = Column(Text, nullable=False)
    embedding = Column(JSON, nullable=True)
    source = Column(String(100), nullable=True)
    tags = Column(JSON, nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class Settings(Base):
    __tablename__ = "settings"

    key = Column(String(100), primary_key=True)
    value = Column(JSON, nullable=False)
    description = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)