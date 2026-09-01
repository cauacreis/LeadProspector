import asyncio
import json
import subprocess
import os
from pathlib import Path
from typing import Optional, Callable
from loguru import logger

from leadprospector.config import settings
from leadprospector.database.models import Lead, Message, MessageDirection, ChannelType


class BaileysBridge:
    def __init__(self):
        self.process: Optional[subprocess.Popen] = None
        self.session_path = Path(settings.whatsapp.session_path)
        self.session_path.mkdir(parents=True, exist_ok=True)
        self.message_handler: Optional[Callable] = None
        self.connected = False
        self.phone_number = settings.whatsapp.phone_number

    async def start(self):
        bot_dir = Path(__file__).parent.parent.parent.parent / "baileys-bot"
        if not bot_dir.exists():
            logger.error(f"Baileys bot directory not found: {bot_dir}")
            return False

        env = os.environ.copy()
        env.update({
            "SESSION_PATH": str(self.session_path.absolute()),
            "PHONE_NUMBER": self.phone_number,
            "PORT": "3001",
        })

        self.process = subprocess.Popen(
            ["node", "bot.js"],
            cwd=bot_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        await asyncio.sleep(3)

        if self.process.poll() is not None:
            stdout, stderr = self.process.communicate()
            logger.error(f"Baileys failed to start: {stderr.decode()}")
            return False

        logger.info("Baileys bridge started")
        return True

    async def stop(self):
        if self.process:
            self.process.terminate()
            try:
                await asyncio.wait_for(
                    asyncio.to_thread(self.process.wait),
                    timeout=5
                )
            except asyncio.TimeoutError:
                self.process.kill()
            logger.info("Baileys bridge stopped")

    def set_message_handler(self, handler: Callable):
        self.message_handler = handler

    async def send_message(self, to: str, message: str) -> bool:
        if not self.process or self.process.poll() is not None:
            logger.error("Baileys not running")
            return False

        try:
            payload = {
                "type": "send",
                "to": to,
                "message": message,
            }
            self.process.stdin.write((json.dumps(payload) + "\n").encode())
            await self.process.stdin.drain()
            return True
        except Exception as e:
            logger.error(f"Failed to send message: {e}")
            return False

    async def send_media(self, to: str, media_path: str, caption: str = "") -> bool:
        if not self.process or self.process.poll() is not None:
            return False

        try:
            payload = {
                "type": "send_media",
                "to": to,
                "media_path": media_path,
                "caption": caption,
            }
            self.process.stdin.write((json.dumps(payload) + "\n").encode())
            await self.process.stdin.drain()
            return True
        except Exception as e:
            logger.error(f"Failed to send media: {e}")
            return False


class WhatsAppManager:
    def __init__(self):
        self.bridge = BaileysBridge()
        self.running = False

    async def start(self):
        if settings.whatsapp.provider != "baileys":
            logger.info("WhatsApp provider is not Baileys, skipping")
            return

        success = await self.bridge.start()
        if success:
            self.running = True
            asyncio.create_task(self._monitor_process())

    async def _monitor_process(self):
        while self.running and self.bridge.process:
            if self.bridge.process.poll() is not None:
                logger.error("Baileys process died, restarting...")
                await asyncio.sleep(5)
                await self.bridge.start()
            await asyncio.sleep(10)

    async def stop(self):
        self.running = False
        await self.bridge.stop()

    async def send_message(self, lead: Lead, message: str) -> bool:
        if not lead.whatsapp and not lead.phone:
            logger.warning(f"No WhatsApp/phone for lead {lead.id}")
            return False

        to = lead.whatsapp or lead.phone
        to = self._format_phone(to)

        return await self.bridge.send_message(to, message)

    async def send_template(self, lead: Lead, template_name: str, variables: dict) -> bool:
        from leadprospector.conversation.templates import get_template
        from leadprospector.database.models import ConversationStage

        for stage in ConversationStage:
            template = get_template(stage, ChannelType.WHATSAPP)
            if template and template_name in str(template):
                message = template.format(**variables)
                return await self.send_message(lead, message)

        logger.warning(f"Template {template_name} not found")
        return False

    def _format_phone(self, phone: str) -> str:
        digits = "".join(filter(str.isdigit, phone))
        if not digits.startswith("55"):
            digits = "55" + digits
        return digits + "@s.whatsapp.net"

    def set_message_handler(self, handler: Callable):
        self.bridge.set_message_handler(handler)


whatsapp_manager = WhatsAppManager()