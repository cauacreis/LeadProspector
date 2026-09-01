from leadprospector.config import settings
from leadprospector.database import init_db, close_db, get_session, get_db
from leadprospector.discovery import discover_leads, ScraperRegistry, RawLead
from leadprospector.qualification import qualify_lead, enrich_lead, LeadScorer, IntentDetector
from leadprospector.conversation import conversation_engine, ConversationEngine, objection_handler, handoff_manager
from leadprospector.channels.whatsapp import whatsapp_manager, session_manager, business_api
from leadprospector.crm import PipelineManager, create_pipeline_manager, crm_integrations
from leadprospector.analytics import get_analytics
from leadprospector.scheduler import scheduler
from leadprospector.knowledge import knowledge_base, seed_knowledge_base
from leadprospector.ai import get_chat_client, get_embedding_client, create_embedding, get_provider_info

__version__ = "0.1.0"

__all__ = [
    "settings",
    "init_db",
    "close_db",
    "get_session",
    "get_db",
    "discover_leads",
    "ScraperRegistry",
    "RawLead",
    "qualify_lead",
    "enrich_lead",
    "LeadScorer",
    "IntentDetector",
    "conversation_engine",
    "ConversationEngine",
    "objection_handler",
    "handoff_manager",
    "whatsapp_manager",
    "session_manager",
    "business_api",
    "PipelineManager",
    "create_pipeline_manager",
    "crm_integrations",
    "get_analytics",
    "scheduler",
    "knowledge_base",
    "seed_knowledge_base",
    "get_chat_client",
    "get_embedding_client",
    "create_embedding",
    "get_provider_info",
]