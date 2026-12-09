from openai import AsyncOpenAI

from app.config import Settings


def create_llm_client(settings: Settings) -> AsyncOpenAI:
    """Клиент любого OpenAI-совместимого API (OpenRouter и аналоги).

    URL, ключ и дополнительные заголовки берутся из конфигурации.
    """
    headers: dict[str, str] = {}
    if settings.llm_http_referer:
        headers["HTTP-Referer"] = settings.llm_http_referer
    if settings.llm_app_title:
        headers["X-Title"] = settings.llm_app_title
    return AsyncOpenAI(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        timeout=settings.llm_timeout,
        default_headers=headers or None,
    )
