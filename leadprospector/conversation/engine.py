from enum import Enum
from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime
import uuid
from loguru import logger

from leadprospector.database.models import ConversationStage, ChannelType, Lead
from leadprospector.config import settings


class ConversationState:
    def __init__(self):
        self.stage = ConversationStage.GREETING
        self.data = {}
        self.turn_count = 0
        self.last_user_message = ""
        self.last_agent_message = ""
        self.objections_raised = []
        self.qualification_answers = {}
        self.meeting_scheduled = False
        self.proposal_sent = False


@dataclass
class ConversationContext:
    lead: Lead
    conversation_id: str
    channel: ChannelType
    state: ConversationState = field(default_factory=ConversationState)
    created_at: datetime = field(default_factory=datetime.utcnow)
    updated_at: datetime = field(default_factory=datetime.utcnow)


class ConversationEngine:
    def __init__(self):
        self.contexts: dict[str, ConversationContext] = {}

    def get_or_create_context(
        self,
        lead: Lead,
        conversation_id: str,
        channel: ChannelType,
    ) -> ConversationContext:
        if conversation_id not in self.contexts:
            self.contexts[conversation_id] = ConversationContext(
                lead=lead,
                conversation_id=conversation_id,
                channel=channel,
            )
        return self.contexts[conversation_id]

    async def process_message(
        self,
        context: ConversationContext,
        user_message: str,
    ) -> tuple[str, ConversationStage]:
        context.state.turn_count += 1
        context.state.last_user_message = user_message
        context.updated_at = datetime.utcnow()

        intent_signals = await self._analyze_intent(user_message, context)

        next_stage = self._determine_next_stage(context, intent_signals)
        context.state.stage = next_stage

        response = await self._generate_response(context, next_stage, intent_signals)

        context.state.last_agent_message = response
        return response, next_stage

    async def _analyze_intent(self, message: str, context: ConversationContext) -> dict:
        from leadprospector.qualification.scorer import IntentDetector
        detector = IntentDetector()
        score, signals = await detector.detect(message, context.lead)
        return {
            "intent_score": score,
            "signals": signals,
            "is_objection": self._is_objection(message),
            "is_question": "?" in message,
            "is_positive": any(w in message.lower() for w in ["sim", "yes", "interess", "quero", "gostaria", "ok", "certo"]),
            "is_negative": any(w in message.lower() for w in ["não", "no ", "nao", "never", "não quero"]),
        }

    def _is_objection(self, message: str) -> bool:
        objection_keywords = [
            "caro", "expensive", "price", "preço", "orçamento", "budget",
            "tempo", "time", "agora não", "not now", "depois", "later",
            "concorrente", "competitor", "outro", "another",
            "confio", "trust", "segurança", "security",
            "preciso pensar", "think about", "decidir", "decide",
        ]
        msg_lower = message.lower()
        return any(kw in msg_lower for kw in objection_keywords)

    def _determine_next_stage(self, context: ConversationContext, intent: dict) -> ConversationStage:
        current = context.state.stage

        if intent["is_objection"]:
            return ConversationStage.OBJECTION_HANDLING

        stage_flow = {
            ConversationStage.GREETING: ConversationStage.QUALIFICATION,
            ConversationStage.QUALIFICATION: ConversationStage.DISCOVERY,
            ConversationStage.DISCOVERY: ConversationStage.VALUE_DEMO,
            ConversationStage.VALUE_DEMO: ConversationStage.CLOSING,
            ConversationStage.OBJECTION_HANDLING: ConversationStage.VALUE_DEMO,
            ConversationStage.CLOSING: ConversationStage.CLOSED_WON,
        }

        if current in stage_flow:
            if current == ConversationStage.QUALIFICATION and context.state.turn_count >= 3:
                return ConversationStage.DISCOVERY
            if current == ConversationStage.DISCOVERY and context.state.turn_count >= 5:
                return ConversationStage.VALUE_DEMO
            if current == ConversationStage.VALUE_DEMO and context.state.turn_count >= 7:
                return ConversationStage.CLOSING
            return stage_flow[current]

        return current

    async def _generate_response(
        self,
        context: ConversationContext,
        stage: ConversationStage,
        intent: dict,
    ) -> str:
        from leadprospector.conversation.templates import get_template

        template = get_template(stage, context.channel)
        if not template:
            return self._fallback_response(stage)

        variables = self._build_template_variables(context, intent)
        response = template.format(**variables)

        return response

    def _build_template_variables(self, context: ConversationContext, intent: dict) -> dict:
        lead = context.lead
        return {
            "first_name": lead.first_name or "lá",
            "company": lead.company or "sua empresa",
            "title": lead.title or "sua posição",
            "product_name": settings.product.name,
            "product_description": settings.product.description,
            "low_ticket_price": settings.product.pricing_low_ticket,
            "high_ticket_price": settings.product.pricing_high_ticket,
            "value_props": "\n".join(f"• {v}" for v in settings.product.value_props),
            "turn_count": context.state.turn_count,
        }

    def _fallback_response(self, stage: ConversationStage) -> str:
        fallbacks = {
            ConversationStage.GREETING: "Oi! Tudo bem? Vi que {company} pode se beneficiar do {product_name}. Quer conversar?",
            ConversationStage.QUALIFICATION: "Entendi. Me conta: qual seu maior desafio hoje em {company}?",
            ConversationStage.DISCOVERY: "Interessante. Como vocês lidam com isso atualmente?",
            ConversationStage.VALUE_DEMO: "O {product_name} ajuda justamente nisso. Quer ver um demo rápido?",
            ConversationStage.OBJECTION_HANDLING: "Entendo sua preocupação. Muitos clientes tinham a mesma dúvida...",
            ConversationStage.CLOSING: "Perfeito! Qual o melhor próximo passo para você?",
        }
        return fallbacks.get(stage, "Me conta mais sobre isso.")


conversation_engine = ConversationEngine()