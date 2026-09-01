import json
import re
from typing import Optional
from dataclasses import dataclass
from loguru import logger

from leadprospector.config import settings
from leadprospector.ai.client import get_chat_client


@dataclass
class SearchStrategy:
    name: str
    description: str
    keywords: list[str]
    sources: list[str]
    priority: int = 1
    max_results_per_keyword: int = 10


class KeywordGenerator:
    def __init__(self):
        self.client = get_chat_client()
        self._cache: dict[str, list[SearchStrategy]] = {}

    async def generate_strategies(self, force_refresh: bool = False) -> list[SearchStrategy]:
        cache_key = f"{settings.ai.model}:{settings.product.name}:{settings.icp.description}"
        
        if not force_refresh and cache_key in self._cache:
            return self._cache[cache_key]

        strategies = await self._generate_with_ai()
        
        # Add built-in fallback strategies
        strategies.extend(self._get_fallback_strategies())
        
        # Deduplicate and sort by priority
        seen = set()
        unique_strategies = []
        for s in strategies:
            key = (s.name, tuple(s.keywords))
            if key not in seen:
                seen.add(key)
                unique_strategies.append(s)
        
        unique_strategies.sort(key=lambda x: -x.priority)
        self._cache[cache_key] = unique_strategies
        
        return unique_strategies

    async def _generate_with_ai(self) -> list[SearchStrategy]:
        if not settings.ai.api_key:
            logger.warning("No AI API key, using fallback strategies only")
            return []

        prompt = f"""
You are an expert B2B lead generation strategist. Generate search strategies to find ideal customers.

PRODUCT: {settings.product.name}
DESCRIPTION: {settings.product.description}
VALUE PROPS: {', '.join(settings.product.value_props)}
PRICING: ${settings.product.pricing_low_ticket} (low) - ${settings.product.pricing_high_ticket} (high)

ICP DESCRIPTION: {settings.icp.description}

GEO TARGETS: {', '.join(settings.discovery.geo)}

Generate 8-12 search strategies covering different angles:
1. Company-level searches (industry, size, tech stack, funding)
2. Role-level searches (decision makers, influencers)
3. Technology/stack searches (tools they use)
4. Intent signal searches (hiring, funding, expansion)
5. Problem/pain-point searches (keywords indicating need)
6. Competitor/alternative searches
7. Event/trigger-based searches
8. Geographic-specific searches

For each strategy, provide:
- name: short identifier
- description: what this strategy targets
- keywords: 5-10 specific search terms/queries
- sources: which sources to use ["google_maps", "linkedin", "apollo", "hunter", "website", "crunchbase", "harmonic", "builtwith"]
- priority: 1-10 (10 = highest)
- max_results_per_keyword: 5-20

Return ONLY valid JSON array:
[
  {{
    "name": "saas_cto_linkedin",
    "description": "Find CTOs at B2B SaaS companies via LinkedIn",
    "keywords": ["CTO SaaS", "VP Engineering B2B software", "Head of Engineering startup"],
    "sources": ["apollo", "linkedin"],
    "priority": 10,
    "max_results_per_keyword": 15
  }}
]
"""

        try:
            kwargs = {
                "model": settings.ai.model,
                "temperature": 0.4,
                "max_tokens": 3000,
                "messages": [
                    {"role": "system", "content": "You are an expert B2B lead generation strategist. Output ONLY valid JSON array."},
                    {"role": "user", "content": prompt},
                ],
            }
            if settings.ai.provider not in ["anthropic"]:
                kwargs["response_format"] = {"type": "json_object"}

            response = await self.client.chat.completions.create(**kwargs)
            content = response.choices[0].message.content

            if settings.ai.provider == "anthropic":
                json_match = re.search(r'\[.*\]', content, re.DOTALL)
                content = json_match.group(0) if json_match else content

            # Handle if AI returns object with "strategies" key
            data = json.loads(content)
            if isinstance(data, dict) and "strategies" in data:
                data = data["strategies"]

            strategies = []
            for item in data:
                strategies.append(SearchStrategy(
                    name=item.get("name", "unknown"),
                    description=item.get("description", ""),
                    keywords=item.get("keywords", []),
                    sources=item.get("sources", ["google_maps"]),
                    priority=item.get("priority", 5),
                    max_results_per_keyword=item.get("max_results_per_keyword", 10),
                ))

            logger.info(f"Generated {len(strategies)} AI-powered search strategies")
            return strategies

        except Exception as e:
            logger.error(f"AI keyword generation failed: {e}")
            return []

    def _get_fallback_strategies(self) -> list[SearchStrategy]:
        icp_desc = settings.icp.description.lower()
        product_name = settings.product.name.lower()
        
        # Extract key terms from ICP
        industry_terms = []
        if "saas" in icp_desc: industry_terms.extend(["SaaS", "Software as a Service", "B2B SaaS"])
        if "software" in icp_desc: industry_terms.extend(["software company", "software startup", "tech company"])
        if "fintech" in icp_desc: industry_terms.extend(["fintech", "financial technology"])
        if "healthtech" in icp_desc or "health" in icp_desc: industry_terms.extend(["healthtech", "digital health"])
        if "edtech" in icp_desc: industry_terms.extend(["edtech", "education technology"])
        if "ecommerce" in icp_desc or "e-commerce" in icp_desc: industry_terms.extend(["ecommerce", "e-commerce", "online retail"])
        
        # Role terms
        role_terms = ["CTO", "VP Engineering", "Head of Engineering", "Engineering Manager", "Technical Lead", "Founder", "Co-founder", "CEO"]
        
        # Tech stack terms
        tech_terms = ["React", "Node.js", "Python", "TypeScript", "AWS", "Kubernetes", "PostgreSQL", "MongoDB"]
        
        # Size terms
        size_terms = []
        import re
        size_match = re.search(r'(\d+)[\s-]?(\d+)?\s*(?:employees|staff|people|funcionários)', icp_desc)
        if size_match:
            min_size = int(size_match.group(1))
            max_size = int(size_match.group(2)) if size_match.group(2) else min_size * 10
            size_terms.append(f"{min_size}-{max_size} employees")
        else:
            size_terms = ["10-50 employees", "50-200 employees", "200-500 employees"]

        strategies = [
            SearchStrategy(
                name="icp_company_google_maps",
                description="Find companies matching ICP via Google Maps",
                keywords=[f"{ind} {size} in {geo}" for ind in industry_terms[:3] for size in size_terms[:2] for geo in settings.discovery.geo[:3]],
                sources=["google_maps", "website"],
                priority=9,
                max_results_per_keyword=15,
            ),
            SearchStrategy(
                name="decision_makers_apollo",
                description="Find decision makers at ICP companies via Apollo",
                keywords=[f"{role} {ind}" for role in role_terms[:4] for ind in industry_terms[:3]],
                sources=["apollo", "hunter"],
                priority=10,
                max_results_per_keyword=20,
            ),
            SearchStrategy(
                name="tech_stack_builtwith",
                description="Find companies using specific technologies",
                keywords=[f"companies using {tech}" for tech in tech_terms[:5]],
                sources=["builtwith", "apollo"],
                priority=7,
                max_results_per_keyword=10,
            ),
            SearchStrategy(
                name="funding_signals_crunchbase",
                description="Find recently funded companies in ICP space",
                keywords=[f"{ind} startup funding" for ind in industry_terms[:3]] + ["series A funding", "series B funding", "seed funding"],
                sources=["crunchbase", "harmonic"],
                priority=8,
                max_results_per_keyword=10,
            ),
            SearchStrategy(
                name="hiring_signals_linkedin",
                description="Find companies hiring for engineering roles",
                keywords=[f"hiring {role}" for role in role_terms[:3]] + ["engineering jobs", "software engineer hiring"],
                sources=["linkedin", "apollo"],
                priority=7,
                max_results_per_keyword=15,
            ),
            SearchStrategy(
                name="competitor_alternatives",
                description="Find companies using competitor tools",
                keywords=[f"alternatives to {product_name}", f"{product_name} competitors", f"vs {product_name}"],
                sources=["apollo", "google_maps"],
                priority=6,
                max_results_per_keyword=10,
            ),
            SearchStrategy(
                name="intent_keywords",
                description="Search for companies expressing pain points",
                keywords=[
                    "scale engineering team", "reduce cloud costs", "improve deployment speed",
                    "technical debt", "legacy migration", "microservices migration",
                    "engineering productivity", "developer experience"
                ],
                sources=["google_maps", "apollo", "linkedin"],
                priority=7,
                max_results_per_keyword=10,
            ),
        ]
        
        # Add geo-specific strategies
        for geo in settings.discovery.geo[:3]:
            strategies.append(SearchStrategy(
                name=f"geo_{geo.lower()}_companies",
                description=f"Find ICP companies in {geo}",
                keywords=[f"{ind} in {geo}" for ind in industry_terms[:3]] + [f"{role} {geo}" for role in role_terms[:2]],
                sources=["google_maps", "apollo"],
                priority=6,
                max_results_per_keyword=10,
            ))
        
        return strategies


async def get_search_strategies() -> list[SearchStrategy]:
    generator = KeywordGenerator()
    return await generator.generate_strategies()


def get_fallback_strategies() -> list[SearchStrategy]:
    generator = KeywordGenerator()
    return generator._get_fallback_strategies()