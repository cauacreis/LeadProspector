from openai import AsyncOpenAI
from typing import Optional, List
from loguru import logger

from leadprospector.config import settings


def get_chat_client() -> AsyncOpenAI:
    """Get async client for chat completions."""
    return AsyncOpenAI(
        api_key=settings.ai.api_key or "dummy",
        base_url=settings.ai.resolved_base_url,
    )


def get_embedding_client() -> Optional[AsyncOpenAI]:
    """Get async client for embeddings. Returns None if provider doesn't support embeddings."""
    if not settings.ai.supports_native_embeddings:
        logger.warning(f"Provider {settings.ai.provider} doesn't support native embeddings, using OpenAI fallback")
        return AsyncOpenAI(
            api_key=settings.ai.embedding_api_key or settings.ai.api_key,
            base_url=settings.ai.resolved_embedding_base_url or "https://api.openai.com/v1",
        )
    return AsyncOpenAI(
        api_key=settings.ai.embedding_api_key or settings.ai.api_key,
        base_url=settings.ai.resolved_embedding_base_url,
    )


async def create_embedding(text: str, model: str = None) -> List[float]:
    """Create embedding for a single text."""
    client = get_embedding_client()
    if not client:
        return []

    model = model or settings.ai.resolved_embedding_model
    try:
        response = await client.embeddings.create(
            model=model,
            input=text,
        )
        return response.data[0].embedding
    except Exception as e:
        logger.error(f"Embedding creation failed: {e}")
        return []


async def create_embeddings(texts: List[str], model: str = None) -> List[List[float]]:
    """Create embeddings for multiple texts."""
    client = get_embedding_client()
    if not client:
        return [[] for _ in texts]

    model = model or settings.ai.resolved_embedding_model
    try:
        response = await client.embeddings.create(
            model=model,
            input=texts,
        )
        return [d.embedding for d in response.data]
    except Exception as e:
        logger.error(f"Batch embedding creation failed: {e}")
        return [[] for _ in texts]


def get_provider_info() -> dict:
    """Get info about current provider configuration."""
    return {
        "provider": settings.ai.provider,
        "model": settings.ai.model,
        "base_url": settings.ai.resolved_base_url,
        "embedding_model": settings.ai.resolved_embedding_model,
        "embedding_base_url": settings.ai.resolved_embedding_base_url,
        "supports_json_mode": settings.ai.provider not in ["anthropic"],
        "supports_embeddings": settings.ai.supports_native_embeddings,
    }