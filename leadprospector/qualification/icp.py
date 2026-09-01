from dataclasses import dataclass, field
from typing import Optional
from pydantic import BaseModel, Field
from loguru import logger


class ICPCriterion(BaseModel):
    field: str
    operator: str = "equals"
    values: list[str] = Field(default_factory=list)
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    weight: float = 1.0
    required: bool = False


class ICPProfile(BaseModel):
    description: str = ""
    criteria: list[ICPCriterion] = Field(default_factory=list)
    min_score: float = 70.0

    def evaluate(self, lead_data: dict) -> tuple[float, list[str]]:
        if not self.criteria:
            return 100.0, ["No criteria defined"]

        total_weight = sum(c.weight for c in self.criteria)
        if total_weight == 0:
            return 0.0, ["No weighted criteria"]

        score = 0.0
        reasons = []
        matched_required = 0
        total_required = sum(1 for c in self.criteria if c.required)

        for criterion in self.criteria:
            lead_value = lead_data.get(criterion.field)
            criterion_score, reason = self._evaluate_criterion(criterion, lead_value)

            weighted_score = criterion_score * criterion.weight
            score += weighted_score

            if reason:
                reasons.append(reason)

            if criterion.required and criterion_score > 0:
                matched_required += 1

        final_score = (score / total_weight) * 100 if total_weight > 0 else 0

        if total_required > 0 and matched_required < total_required:
            final_score *= 0.5
            reasons.append(f"Missing {total_required - matched_required} required criteria")

        return min(final_score, 100.0), reasons

    def _evaluate_criterion(self, criterion: ICPCriterion, lead_value: any) -> tuple[float, str]:
        if lead_value is None:
            return 0.0, f"{criterion.field}: missing"

        lead_str = str(lead_value).lower()

        if criterion.operator == "equals":
            for val in criterion.values:
                if val.lower() in lead_str:
                    return 1.0, f"{criterion.field}: matches '{val}'"
            return 0.0, f"{criterion.field}: no match"

        elif criterion.operator == "contains":
            for val in criterion.values:
                if val.lower() in lead_str:
                    return 1.0, f"{criterion.field}: contains '{val}'"
            return 0.0, f"{criterion.field}: doesn't contain required values"

        elif criterion.operator == "not_contains":
            for val in criterion.values:
                if val.lower() in lead_str:
                    return 0.0, f"{criterion.field}: contains excluded '{val}'"
            return 1.0, f"{criterion.field}: clean"

        elif criterion.operator in ("min", "gte"):
            try:
                num_val = float(lead_value)
                if criterion.min_value is not None and num_val >= criterion.min_value:
                    return 1.0, f"{criterion.field}: {num_val} >= {criterion.min_value}"
                return 0.0, f"{criterion.field}: {num_val} < {criterion.min_value}"
            except (ValueError, TypeError):
                return 0.0, f"{criterion.field}: not a number"

        elif criterion.operator in ("max", "lte"):
            try:
                num_val = float(lead_value)
                if criterion.max_value is not None and num_val <= criterion.max_value:
                    return 1.0, f"{criterion.field}: {num_val} <= {criterion.max_value}"
                return 0.0, f"{criterion.field}: {num_val} > {criterion.max_value}"
            except (ValueError, TypeError):
                return 0.0, f"{criterion.field}: not a number"

        elif criterion.operator == "range":
            try:
                num_val = float(lead_value)
                if criterion.min_value is not None and criterion.max_value is not None:
                    if criterion.min_value <= num_val <= criterion.max_value:
                        return 1.0, f"{criterion.field}: {num_val} in range [{criterion.min_value}, {criterion.max_value}]"
                return 0.0, f"{criterion.field}: {num_val} out of range"
            except (ValueError, TypeError):
                return 0.0, f"{criterion.field}: not a number"

        return 0.0, f"{criterion.field}: unknown operator"


def parse_icp_description(description: str) -> ICPProfile:
    profile = ICPProfile(description=description)

    desc_lower = description.lower()

    if "saas" in desc_lower or "software" in desc_lower:
        profile.criteria.append(ICPCriterion(
            field="industry",
            operator="contains",
            values=["saas", "software", "technology", "tech"],
            weight=2.0,
            required=True,
        ))

    if "b2b" in desc_lower:
        profile.criteria.append(ICPCriterion(
            field="industry",
            operator="not_contains",
            values=["b2c", "consumer", "retail", "ecommerce"],
            weight=1.5,
        ))

    import re
    employees_match = re.search(r"(\d+)[\s-]?(\d+)?\s*(?:employees|staff|people|funcionários)", desc_lower)
    if employees_match:
        min_emp = int(employees_match.group(1))
        max_emp = int(employees_match.group(2)) if employees_match.group(2) else min_emp * 10
        profile.criteria.append(ICPCriterion(
            field="company_size",
            operator="range",
            min_value=min_emp,
            max_value=max_emp,
            weight=1.5,
        ))

    revenue_match = re.search(r"(\$?\d+(?:\.\d+)?)\s*[mk]?(?:arr|revenue|faturamento)", desc_lower)
    if revenue_match:
        pass

    geo_keywords = {
        "us": ["united states", "usa", "america", "us ", "u.s."],
        "br": ["brazil", "brasil", "br "],
        "eu": ["europe", "european", "eu "],
        "latam": ["latin america", "latam", "américa latina"],
    }

    for geo_code, keywords in geo_keywords.items():
        if any(k in desc_lower for k in keywords):
            profile.criteria.append(ICPCriterion(
                field="country",
                operator="equals",
                values=[geo_code.upper()],
                weight=1.0,
            ))
            break

    tech_keywords = ["react", "node", "python", "java", "go", "rust", "kubernetes", "aws", "gcp", "azure"]
    found_tech = [t for t in tech_keywords if t in desc_lower]
    if found_tech:
        profile.criteria.append(ICPCriterion(
            field="tech_stack",
            operator="contains",
            values=found_tech,
            weight=1.0,
        ))

    role_keywords = ["cto", "ceo", "founder", "co-founder", "vp engineering", "head of engineering", "engineering manager"]
    found_roles = [r for r in role_keywords if r in desc_lower]
    if found_roles:
        profile.criteria.append(ICPCriterion(
            field="title",
            operator="contains",
            values=found_roles,
            weight=2.0,
            required=True,
        ))

    return profile


DEFAULT_ICP = parse_icp_description("B2B SaaS companies, 10-500 employees, $1M+ ARR")