from leadprospector.qualification.icp import ICPProfile, ICPCriterion, parse_icp_description, DEFAULT_ICP
from leadprospector.qualification.scorer import LeadScorer, IntentDetector
from leadprospector.qualification.enricher import LeadEnricher, enrich_lead

__all__ = [
    "ICPProfile",
    "ICPCriterion",
    "parse_icp_description",
    "DEFAULT_ICP",
    "LeadScorer",
    "IntentDetector",
    "LeadEnricher",
    "enrich_lead",
]


async def qualify_lead(lead, icp: ICPProfile = None) -> tuple[float, str, dict]:
    scorer = LeadScorer(icp or DEFAULT_ICP)
    score, reasoning, details = await scorer.score(lead)

    if settings.qualification.auto_enrich:
        from leadprospector.qualification.enricher import enrich_lead
        lead = await enrich_lead(lead)

    return score, reasoning, details


from leadprospector.config import settings