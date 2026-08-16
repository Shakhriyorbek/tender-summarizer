"""Клиент Anthropic, один на приложение.

Создаётся в lifespan, а не при импорте: так отсутствие ключа падает на старте
с внятным сообщением, а не на первом запросе пользователя.
"""

import logging

from anthropic import AsyncAnthropic

from app.config import settings

logger = logging.getLogger(__name__)

_client: AsyncAnthropic | None = None


def initialize_llm_client() -> None:
    """Создаёт общий клиент. Повторный вызов ничего не делает."""
    global _client
    if _client is not None:
        return

    # Пустой api_key здесь нормален: SDK сам возьмёт ANTHROPIC_API_KEY из
    # окружения, а если и его нет — профиль из `ant auth login`.
    _client = AsyncAnthropic(
        api_key=settings.anthropic_api_key or None,
        timeout=settings.llm_timeout_seconds,
    )
    logger.info(
        "LLM-клиент готов: model=%s effort=%s timeout=%.0fs",
        settings.llm_model,
        settings.llm_effort,
        settings.llm_timeout_seconds,
    )


def get_llm_client() -> AsyncAnthropic:
    """Отдаёт общий клиент. Падает, если его ещё не создали."""
    if _client is None:
        raise RuntimeError("LLM-клиент не инициализирован — сначала initialize_llm_client()")
    return _client


async def close_llm_client() -> None:
    """Закрывает клиент на остановке приложения."""
    global _client
    if _client is not None:
        await _client.close()
        _client = None
