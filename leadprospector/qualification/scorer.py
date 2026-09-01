import json
import re
from typing import Optional
from loguru import logger

from leadprospector.config import settings
from leadprospector.ai.client import get_chat_client
from leadprospector.qualification.icp import ICPProfile, parse_icp_description
from leadprospector.discovery.base import RawLead


class LeadScorer:
    def __init__(self, icp: ICPProfile = None):
        self.icp = icp or DEFAULT_ICP
        self.client = get_chat_client()

    async def score(self, lead: RawLead) -> tuple[float, str, dict]:
        icp_score, icp_reasons = self.icp.evaluate(self._lead_to_dict(lead))

        ai_score, ai_reasoning, ai_details = await self._ai_score(lead)

        final_score = (icp_score * 0.4) + (ai_score * 0.6)

        combined_reasoning = f"ICP: {'; '.join(icp_reasons)}. AI: {ai_reasoning}"

        return final_score, combined_reasoning, {
            "icp_score": icp_score,
            "ai_score": ai_score,
            "icp_reasons": icp_reasons,
            "ai_details": ai_details,
        }

    def _lead_to_dict(self, lead: RawLead) -> dict:
        return {
            "email": lead.email,
            "phone": lead.phone,
            "full_name": lead.full_name,
            "title": lead.title,
            "company": lead.company,
            "company_domain": lead.company_domain,
            "industry": lead.industry,
            "company_size": lead.company_size,
            "location": lead.location,
            "country": lead.country,
            "raw_data": lead.raw_data,
        }

    async def _ai_score(self, lead: RawLead) -> tuple[float, str, dict]:
        if not settings.ai.api_key:
            return 50.0, "AI scoring disabled - no API key", {}

        prompt = self._build_prompt(lead)

        try:
            kwargs = {
                "model": settings.ai.model,
                "temperature": 0.3,
                "max_tokens": 500,
                "messages": [
                    {"role": "system", "content": "You are an expert B2B lead qualification analyst. Score leads 0-100 based on fit."},
                    {"role": "user", "content": prompt},
                ],
            }
            if settings.ai.provider not in ["anthropic"]:
                kwargs["response_format"] = {"type": "json_object"}

            response = await self.client.chat.completions.create(**kwargs)

            content = response.choices[0].message.content
            if settings.ai.provider == "anthropic":
                json_match = re.search(r'\{.*\}', content, re.DOTALL)
                content = json_match.group(0) if json_match else content

            result = json.loads(content)
            return (
                result.get("score", 50),
                result.get("reasoning", ""),
                result.get("details", {}),
            )

        except Exception as e:
            logger.error(f"AI scoring failed: {e}")
            return 50.0, f"AI scoring error: {str(e)}", {}

    def _build_prompt(self, lead: RawLead) -> str:
        lead_info = self._lead_to_dict(lead)

        return f"""
Product: {settings.product.name}
Description: {settings.product.description}
Value Props: {', '.join(settings.product.value_props)}
Pricing: Low-ticket ${settings.product.pricing_low_ticket}, High-ticket ${settings.product.pricing_high_ticket}

ICP Description: {self.icp.description}

Lead Data:
{json.dumps(lead_info, indent=2, default=str)}

Score this lead 0-100 based on:
1. ICP fit (role, industry, company size, geography)
2. Buying authority (title suggests decision maker?)
3. Pain point alignment (likely to need our solution?)
4. Engagement signals (has contact info, recent activity)
5. Timing (company growth, funding, hiring signals)

Return JSON:
{{
  "score": 0-100,
  "reasoning": "brief explanation",
  "details": {{
    "authority": 0-100,
    "need": 0-100,
    "timing": 0-100,
    "budget": 0-100,
    "engagement": 0-100
  }}
}}
"""


class IntentDetector:
    def __init__(self):
        self.client = get_chat_client()

    async def detect(self, text: str, lead: RawLead = None) -> tuple[float, list[str]]:
        if not settings.ai.api_key or not text.strip():
            return 0.0, []

        prompt = f"""
Analyze this message for buying intent signals:

Message: "{text}"

Product: {settings.product.name} - {settings.product.description}

Return JSON:
{{
  "intent_score": 0.0-1.0,
  "signals": ["signal1", "signal2"],
  "stage": "awareness|consideration|decision",
  "urgency": "low|medium|high"
}}
"""

        try:
            kwargs = {
                "model": settings.ai.model,
                "temperature": 0.2,
                "max_tokens": 300,
                "messages": [
                    {"role": "system", "content": "You are a buying intent detection expert."},
                    {"role": "user", "content": prompt},
                ],
            }
            if settings.ai.provider not in ["anthropic"]:
                kwargs["response_format"] = {"type": "json_object"}

            response = await self.client.chat.completions.create(**kwargs)

            content = response.choices[0].message.content
            if settings.ai.provider == "anthropic":
                json_match = re.search(r'\{.*\}', content, re.DOTALL)
                content = json_match.group(0) if json_match else content

            result = json.loads(content)
            return result.get("intent_score", 0.0), result.get("signals", [])

        except Exception as e:
            logger.error(f"Intent detection failed: {e}")
            return 0.0, []


DEFAULT_ICP = parse_icp_description(settings.icp.description)