from typing import Optional
from loguru import logger

from leadprospector.config import settings
from leadprospector.channels.whatsapp.baileys_bridge import whatsapp_manager
from leadprospector.channels.whatsapp.business_api import business_api
from leadprospector.database.models import Lead, ChannelType


class WhatsAppSessionManager:
    def __init__(self):
        self.provider = settings.whatsapp.provider

    async def send_message(self, lead: Lead, message: str) -> bool:
        if self.provider == "baileys":
            return await whatsapp_manager.send_message(lead, message)
        elif self.provider == "business_api":
            return await business_api.send_text(lead.whatsapp or lead.phone, message)
        else:
            logger.error(f"Unknown WhatsApp provider: {self.provider}")
            return False

    async def send_template(self, lead: Lead, template_name: str, variables: dict) -> bool:
        if self.provider == "baileys":
            return await whatsapp_manager.send_template(lead, template_name, variables)
        elif self.provider == "business_api":
            return await business_api.send_template(
                lead.whatsapp or lead.phone,
                template_name,
                components=[{"type": "body", "parameters": [{"type": "text", "text": v} for v in variables.values()]}]
            )
        return False

    async def send_media(self, lead: Lead, media_url: str, media_type: str, caption: str = "") -> bool:
        if self.provider == "baileys":
            return await whatsapp_manager.bridge.send_media(lead.whatsapp or lead.phone, media_url, caption)
        elif self.provider == "business_api":
            return await business_api.send_media(lead.whatsapp or lead.phone, media_url, media_type, caption)
        return False

    def get_provider(self) -> str:
        return self.provider


session_manager = WhatsAppSessionManager()