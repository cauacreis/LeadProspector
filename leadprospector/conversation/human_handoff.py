from typing import Optional
from dataclasses import dataclass
from datetime import datetime
from loguru import logger

from leadprospector.database.models import Lead, Conversation
from leadprospector.config import settings


@dataclass
class HandoffRequest:
    lead_id: str
    conversation_id: str
    reason: str
    urgency: str = "normal"
    context_summary: str = ""
    suggested_action: str = ""
    created_at: datetime = None

    def __post_init__(self):
        if self.created_at is None:
            self.created_at = datetime.utcnow()


class HumanHandoffManager:
    def __init__(self):
        self.pending_handoffs: list[HandoffRequest] = []
        self.handoff_handlers = []

    def should_handoff(self, conversation: Conversation, lead: Lead, last_message: str) -> tuple[bool, str]:
        if conversation.human_takeover:
            return True, "Already in human handoff"

        handoff_triggers = [
            (self._check_explicit_request, "Explicit human request"),
            (self._check_complex_objection, "Complex objection"),
            (self._check_high_value_lead, "High-value lead"),
            (self._check_technical_question, "Technical question"),
            (self._check_negative_sentiment, "Negative sentiment"),
            (self._check_stalled_conversation, "Stalled conversation"),
        ]

        for check_func, reason in handoff_triggers:
            should, detail = check_func(conversation, lead, last_message)
            if should:
                return True, f"{reason}: {detail}"

        return False, ""

    def _check_explicit_request(self, conversation: Conversation, lead: Lead, message: str) -> tuple[bool, str]:
        keywords = [
            "falar com humano", "talk to human", "atendente", "agent",
            "pessoa real", "real person", "gerente", "manager",
            "suporte", "support", "reclamação", "complaint",
        ]
        msg_lower = message.lower()
        for kw in keywords:
            if kw in msg_lower:
                return True, f"Keyword: {kw}"
        return False, ""

    def _check_complex_objection(self, conversation: Conversation, lead: Lead, message: str) -> tuple[bool, str]:
        from leadprospector.conversation.objection_handler import objection_handler
        objections = objection_handler.detect_objection(message)
        if len(objections) >= 2:
            return True, f"Multiple objections: {objections}"
        return False, ""

    def _check_high_value_lead(self, conversation: Conversation, lead: Lead, message: str) -> tuple[bool, str]:
        if lead.icp_score and lead.icp_score >= 90:
            return True, f"High ICP score: {lead.icp_score}"
        if lead.intent_score and lead.intent_score >= 0.8:
            return True, f"High intent: {lead.intent_score}"
        return False, ""

    def _check_technical_question(self, conversation: Conversation, lead: Lead, message: str) -> tuple[bool, str]:
        tech_keywords = [
            "api", "integração", "integration", "webhook", "database",
            "segurança", "security", "compliance", "lgpd", "gdpr",
            "sso", "saml", "oauth", "on-premise", "self-hosted",
            "escalabilidade", "scalability", "sla", "uptime",
        ]
        msg_lower = message.lower()
        for kw in tech_keywords:
            if kw in msg_lower:
                return True, f"Technical keyword: {kw}"
        return False, ""

    def _check_negative_sentiment(self, conversation: Conversation, lead: Lead, message: str) -> tuple[bool, str]:
        negative_words = [
            "irritado", "angry", "frustrado", "frustrated", "péssimo", "terrible",
            "horrível", "awful", "nunca mais", "never again", "cancelar", "cancel",
        ]
        msg_lower = message.lower()
        for kw in negative_words:
            if kw in msg_lower:
                return True, f"Negative sentiment: {kw}"
        return False, ""

    def _check_stalled_conversation(self, conversation: Conversation, lead: Lead, message: str) -> tuple[bool, str]:
        if conversation.state and conversation.state.get("turn_count", 0) > 10:
            if conversation.current_stage in ["qualification", "discovery"]:
                return True, "Conversation stalled at early stage"
        return False, ""

    def request_handoff(
        self,
        lead: Lead,
        conversation: Conversation,
        reason: str,
        urgency: str = "normal",
    ) -> HandoffRequest:
        context_summary = self._build_context_summary(conversation, lead)

        handoff = HandoffRequest(
            lead_id=str(lead.id),
            conversation_id=str(conversation.id),
            reason=reason,
            urgency=urgency,
            context_summary=context_summary,
            suggested_action=self._suggest_action(conversation, lead),
        )

        self.pending_handoffs.append(handoff)
        logger.warning(f"Handoff requested for lead {lead.id}: {reason}")

        return handoff

    def _build_context_summary(self, conversation: Conversation, lead: Lead) -> str:
        return f"""
Lead: {lead.full_name} ({lead.title} at {lead.company})
ICP Score: {lead.icp_score}
Intent Score: {lead.intent_score}
Channel: {conversation.channel}
Stage: {conversation.current_stage}
Turn Count: {conversation.state.get('turn_count', 0) if conversation.state else 0}
Last Messages: {conversation.state.get('last_user_message', '')[:200] if conversation.state else ''}
        """.strip()

    def _suggest_action(self, conversation: Conversation, lead: Lead) -> str:
        if conversation.current_stage in ["closing", "value_demo"]:
            return "Schedule demo/call immediately"
        elif conversation.current_stage == "objection_handling":
            return "Handle objection with senior rep"
        else:
            return "Qualify and schedule discovery call"

    def get_pending_handoffs(self, urgency: str = None) -> list[HandoffRequest]:
        if urgency:
            return [h for h in self.pending_handoffs if h.urgency == urgency]
        return self.pending_handoffs

    def mark_handled(self, handoff: HandoffRequest):
        if handoff in self.pending_handoffs:
            self.pending_handoffs.remove(handoff)

    def register_handler(self, handler_func):
        self.handoff_handlers.append(handler_func)

    async def notify_handlers(self, handoff: HandoffRequest):
        for handler in self.handoff_handlers:
            try:
                await handler(handoff)
            except Exception as e:
                logger.error(f"Handoff handler failed: {e}")


handoff_manager = HumanHandoffManager()