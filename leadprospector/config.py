from pathlib import Path
from typing import Literal
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ProductConfig(BaseSettings):
    name: str = "LeadProspector"
    description: str = "AI-powered lead generation for B2B SaaS"
    pricing_low_ticket: int = 297
    pricing_high_ticket: int = 5000
    value_props: list[str] = [
        "Automate 90% of prospecting",
        "3x more qualified meetings",
        "24/7 lead engagement",
    ]
    case_studies: list[dict] = []
    faq: dict[str, str] = {}


class ICPConfig(BaseSettings):
    description: str = "B2B SaaS companies, 10-500 employees, $1M+ ARR"
    criteria: list[dict] = []


class DiscoveryConfig(BaseSettings):
    sources: list[str] = ["google_maps", "linkedin"]
    daily_limit: int = 100
    geo: list[str] = ["US", "BR", "EU"]
    google_maps_keywords: list[str] = []
    linkedin_keywords: list[str] = []


class QualificationConfig(BaseSettings):
    min_score: int = 70
    auto_enrich: bool = True
    verify_emails: bool = True
    intent_threshold: float = 0.6


class WhatsAppConfig(BaseSettings):
    provider: Literal["baileys", "business_api"] = "baileys"
    phone_number: str = ""
    session_path: str = "./baileys_session"
    business_api_token: str = ""
    business_api_phone_id: str = ""
    business_api_version: str = "v18.0"


class EmailConfig(BaseSettings):
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    from_email: str = ""
    from_name: str = "LeadProspector"
    use_tls: bool = True


class ConversationConfig(BaseSettings):
    channels: list[str] = ["whatsapp"]
    max_daily_messages: int = 50
    working_hours_start: int = 9
    working_hours_end: int = 18
    timezone: str = "America/Sao_Paulo"
    followup_intervals_days: list[int] = [1, 3, 7, 14, 30]
    sequence: list[dict] = [
        {"delay_hours": 0, "channel": "whatsapp", "template": "cold_opener_v1"},
        {"delay_hours": 24, "channel": "whatsapp", "template": "followup_v1"},
        {"delay_hours": 72, "channel": "email", "template": "email_followup_v1"},
    ]


class CRMConfig(BaseSettings):
    type: Literal["sqlite", "postgresql", "hubspot", "pipedrive"] = "sqlite"
    database_url: str = "sqlite+aiosqlite:///./leadprospector.db"
    auto_advance_stage: bool = True
    hubspot_api_key: str = ""
    pipedrive_api_key: str = ""


class SchedulerConfig(BaseSettings):
    enabled: bool = True
    discovery_interval_hours: int = 24
    qualification_interval_hours: int = 6
    followup_interval_minutes: int = 30
    cleanup_interval_hours: int = 168


class AIConfig(BaseSettings):
    provider: Literal[
        "openai",
        "openrouter",
        "ollama",
        "gemini",
        "groq",
        "anthropic",
        "deepseek",
        "together",
        "fireworks",
        "perplexity",
    ] = "openai"
    api_key: str = ""
    base_url: str = ""
    model: str = "gpt-4o-mini"
    temperature: float = 0.7
    max_tokens: int = 2000
    embedding_model: str = "text-embedding-3-small"
    embedding_base_url: str = ""
    embedding_api_key: str = ""

    @property
    def resolved_base_url(self) -> str:
        if self.base_url:
            return self.base_url
        urls = {
            "openai": "https://api.openai.com/v1",
            "openrouter": "https://openrouter.ai/api/v1",
            "ollama": "http://localhost:11434/v1",
            "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
            "groq": "https://api.groq.com/openai/v1",
            "anthropic": "https://api.anthropic.com/v1",
            "deepseek": "https://api.deepseek.com/v1",
            "together": "https://api.together.xyz/v1",
            "fireworks": "https://api.fireworks.ai/inference/v1",
            "perplexity": "https://api.perplexity.ai",
        }
        return urls.get(self.provider, "https://api.openai.com/v1")

    @property
    def resolved_embedding_base_url(self) -> str:
        if self.embedding_base_url:
            return self.embedding_base_url
        if self.provider in ["gemini", "groq", "deepseek", "together", "fireworks", "perplexity"]:
            return self.resolved_base_url
        return "https://api.openai.com/v1"

    @property
    def resolved_embedding_model(self) -> str:
        if self.provider == "gemini":
            return "text-embedding-004"
        if self.provider == "ollama":
            return "nomic-embed-text"
        return self.embedding_model

    @property
    def supports_native_embeddings(self) -> bool:
        return self.provider in ["openai", "openrouter", "ollama", "gemini", "together", "fireworks"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    product: ProductConfig = ProductConfig()
    icp: ICPConfig = ICPConfig()
    discovery: DiscoveryConfig = DiscoveryConfig()
    qualification: QualificationConfig = QualificationConfig()
    whatsapp: WhatsAppConfig = WhatsAppConfig()
    email: EmailConfig = EmailConfig()
    conversation: ConversationConfig = ConversationConfig()
    crm: CRMConfig = CRMConfig()
    scheduler: SchedulerConfig = SchedulerConfig()
    ai: AIConfig = AIConfig()

    log_level: str = "INFO"
    data_dir: Path = Path("./data")

    @property
    def database_url(self) -> str:
        return self.crm.database_url


settings = Settings()


def load_config_from_yaml(path: str | Path) -> Settings:
    import yaml
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return Settings(**data)