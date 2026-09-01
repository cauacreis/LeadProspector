from typing import Optional
from loguru import logger

from leadprospector.config import settings
from leadprospector.conversation.templates import get_objection_template
from leadprospector.database.models import ChannelType


class ObjectionHandler:
    OBJECTION_TYPES = {
        "price": ["caro", "expensive", "price", "preço", "orçamento", "budget", "dinheiro", "custo"],
        "time": ["tempo", "time", "agora não", "not now", "depois", "later", "ocupado", "busy"],
        "competitor": ["concorrente", "competitor", "outro", "another", "alternativa", "alternative"],
        "trust": ["confio", "trust", "segurança", "security", "garantia", "guarantee", "risco", "risk"],
        "authority": ["preciso perguntar", "need to ask", "meu chefe", "my boss", "decisor", "decision maker"],
        "need": ["não preciso", "don't need", "já tenho", "already have", "resolvido", "solved"],
    }

    def __init__(self):
        self.handlers = {
            "price": self._handle_price,
            "time": self._handle_time,
            "competitor": self._handle_competitor,
            "trust": self._handle_trust,
            "authority": self._handle_authority,
            "need": self._handle_need,
        }

    def detect_objection(self, message: str) -> list[str]:
        msg_lower = message.lower()
        detected = []

        for obj_type, keywords in self.OBJECTION_TYPES.items():
            if any(kw in msg_lower for kw in keywords):
                detected.append(obj_type)

        return detected

    async def handle(
        self,
        objection_type: str,
        message: str,
        channel: ChannelType,
        context: dict = None,
    ) -> str:
        template = get_objection_template(objection_type, channel)
        if template:
            variables = self._build_variables(context or {})
            return template.format(**variables)

        handler = self.handlers.get(objection_type)
        if handler:
            return await handler(message, channel, context or {})

        return self._fallback_response(channel)

    async def _handle_price(self, message: str, channel: ChannelType, context: dict) -> str:
        return (
            f"Entendo que o orçamento é uma preocupação. 😅\n\n"
            f"O {settings.product.name} começa em ${settings.product.pricing_low_ticket}/mês "
            f"e a maioria dos clientes vê ROI em 30-60 dias.\n\n"
            f"Posso fazer uma projeção rápida pro seu caso? Se não fizer sentido, sem compromisso nenhum."
        )

    async def _handle_time(self, message: str, channel: ChannelType, context: dict) -> str:
        return (
            f"Totalmente respeito seu tempo! ⏰\n\n"
            f"A conversa é rapidinha - 15 min no máximo. E eu faço todo o trabalho pesado.\n\n"
            f"Se preferir, mando um vídeo de 2 min resumindo tudo. O que funciona melhor?"
        )

    async def _handle_competitor(self, message: str, channel: ChannelType, context: dict) -> str:
        return (
            f"Legal que já pesquisaram! 👍\n\n"
            f"Nosso diferencial é [diferencial único do {settings.product.name}]. "
            f"Clientes que vieram de concorrentes ganharam [benefício específico].\n\n"
            f"Quer que eu mostre uma comparação lado a lado?"
        )

    async def _handle_trust(self, message: str, channel: ChannelType, context: dict) -> str:
        return (
            f"Super compreensível! 🤝\n\n"
            f"Temos cases de empresas como [exemplo similar] e oferecemos [garantia/trial grátis].\n\n"
            f"Quer falar direto com algum cliente de referência? Posso conectar."
        )

    async def _handle_authority(self, message: str, channel: ChannelType, context: dict) -> str:
        return (
            f"Faz total sentido alinhar com a equipe! 👥\n\n"
            f"Posso mandar um resumo executivo pro seu chefe/equipe? "
            f"Ou faço uma call rápida com vocês dois?\n\n"
            f"O que facilita mais?"
        )

    async def _handle_need(self, message: str, channel: ChannelType, context: dict) -> str:
        return (
            f"Entendi! Se já está resolvido, perfeito. 🎯\n\n"
            f"Só por curiosidade: o que vocês usam hoje? "
            f"Às vezes dá pra complementar ou melhorar algum ponto.\n\n"
            f"Se não, zero problemas - fica a dica pro futuro!"
        )

    def _fallback_response(self, channel: ChannelType) -> str:
        return (
            f"Entendo sua preocupação. Muitos clientes tinham a mesma dúvida no começo. 🤝\n\n"
            f"Quer que eu explique melhor como funciona? Se não fizer sentido, sem problemas!"
        )

    def _build_variables(self, context: dict) -> dict:
        return {
            "product_name": settings.product.name,
            "low_ticket_price": settings.product.pricing_low_ticket,
            "high_ticket_price": settings.product.pricing_high_ticket,
            "value_props": "\n".join(f"• {v}" for v in settings.product.value_props),
            **context,
        }


objection_handler = ObjectionHandler()