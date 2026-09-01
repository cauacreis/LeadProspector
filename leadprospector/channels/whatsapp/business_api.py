import httpx
from typing import Optional
from loguru import logger

from leadprospector.config import settings
from leadprospector.database.models import Lead, ChannelType


class WhatsAppBusinessAPI:
    def __init__(self):
        self.token = settings.whatsapp.business_api_token
        self.phone_id = settings.whatsapp.business_api_phone_id
        self.version = settings.whatsapp.business_api_version
        self.base_url = f"https://graph.facebook.com/{self.version}"

    async def send_text(self, to: str, message: str) -> bool:
        if not self.token or not self.phone_id:
            logger.error("Business API not configured")
            return False

        url = f"{self.base_url}/{self.phone_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }
        data = {
            "messaging_product": "whatsapp",
            "to": self._format_phone(to),
            "type": "text",
            "text": {"body": message},
        }

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.post(url, headers=headers, json=data)
                if resp.status_code == 200:
                    return True
                else:
                    logger.error(f"Business API error: {resp.status_code} - {resp.text}")
                    return False
            except Exception as e:
                logger.error(f"Business API request failed: {e}")
                return False

    async def send_template(self, to: str, template_name: str, language: str = "pt_BR", components: list = None) -> bool:
        if not self.token or not self.phone_id:
            return False

        url = f"{self.base_url}/{self.phone_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }
        data = {
            "messaging_product": "whatsapp",
            "to": self._format_phone(to),
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": language},
            },
        }
        if components:
            data["template"]["components"] = components

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.post(url, headers=headers, json=data)
                return resp.status_code == 200
            except Exception as e:
                logger.error(f"Template send failed: {e}")
                return False

    async def send_media(self, to: str, media_url: str, media_type: str, caption: str = "") -> bool:
        if not self.token or not self.phone_id:
            return False

        url = f"{self.base_url}/{self.phone_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
        }
        data = {
            "messaging_product": "whatsapp",
            "to": self._format_phone(to),
            "type": media_type,
            media_type: {"link": media_url, "caption": caption},
        }

        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.post(url, headers=headers, json=data)
                return resp.status_code == 200
            except Exception as e:
                logger.error(f"Media send failed: {e}")
                return False

    def _format_phone(self, phone: str) -> str:
        digits = "".join(filter(str.isdigit, phone))
        if not digits.startswith("55"):
            digits = "55" + digits
        return digits

    async def verify_webhook(self, mode: str, token: str, challenge: str) -> Optional[str]:
        verify_token = settings.whatsapp.__dict__.get("webhook_verify_token", "")
        if mode == "subscribe" and token == verify_token:
            return challenge
        return None


business_api = WhatsAppBusinessAPI()