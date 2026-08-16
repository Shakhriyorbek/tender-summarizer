"""Единственный вызов модели: текст документа на входе, структура на выходе."""

import logging
from functools import lru_cache
from pathlib import Path

import anthropic
from anthropic import transform_schema
from pydantic import TypeAdapter, ValidationError

from app.clients.llm_client import get_llm_client
from app.config import settings
from app.exceptions import LLMOutputError, LLMUnavailableError
from app.schemas.summary import LLMExtraction

logger = logging.getLogger(__name__)

_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "extraction.md"


@lru_cache(maxsize=1)
def _prompt_template() -> str:
    """Читает промпт с диска один раз."""
    return _PROMPT_PATH.read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def _output_schema() -> dict:
    """Собирает JSON-схему для structured output.

    transform_schema приводит вывод Pydantic к тому подмножеству, которое
    принимает Anthropic: в частности, проставляет additionalProperties: false
    на каждом объекте.
    """
    return transform_schema(TypeAdapter(LLMExtraction).json_schema())


async def extract(document_text: str) -> LLMExtraction:
    """Просит модель заполнить схему по тексту документа.

    Использую messages.create с явным output_config, а не короткий
    messages.parse: в output_config заодно лежит effort, и обе ручки оказываются
    в одном месте, а шаг валидации остаётся на виду.
    """
    client = get_llm_client()
    prompt = _prompt_template().format(document_text=document_text)

    try:
        response = await client.messages.create(
            model=settings.llm_model,
            max_tokens=settings.llm_max_tokens,
            output_config={
                "format": {"type": "json_schema", "schema": _output_schema()},
                "effort": settings.llm_effort,
            },
            messages=[{"role": "user", "content": prompt}],
        )
    except (anthropic.APIConnectionError, anthropic.RateLimitError) as exc:
        raise LLMUnavailableError(f"Модель недоступна: {exc}") from exc
    except anthropic.APIStatusError as exc:
        raise LLMUnavailableError(f"Ошибка обращения к модели: {exc.status_code}") from exc

    # У claude-opus-5 работают классификаторы безопасности, и отказ приходит
    # обычным 200 с пустым или обрезанным content. Если полезть в content[0]
    # не глядя, получим IndexError вместо внятного сообщения.
    if response.stop_reason == "refusal":
        category = getattr(response.stop_details, "category", None)
        raise LLMUnavailableError(
            f"Модель отклонила запрос (категория: {category or 'не указана'})."
        )

    if response.stop_reason == "max_tokens":
        raise LLMOutputError(
            "Ответ модели обрезан по лимиту токенов — увеличьте LLM_MAX_TOKENS "
            "или уменьшите MAX_PAGES_TO_LLM."
        )

    text = next((block.text for block in response.content if block.type == "text"), None)
    if not text:
        raise LLMOutputError("Модель вернула пустой ответ.")

    try:
        extraction = LLMExtraction.model_validate_json(text)
    except ValidationError as exc:
        raise LLMOutputError(f"Ответ модели не соответствует схеме: {exc}") from exc

    logger.info(
        "извлечение готово: требований=%d штрафов=%d токенов вход=%d выход=%d",
        len(extraction.requirements),
        len(extraction.penalties),
        response.usage.input_tokens,
        response.usage.output_tokens,
    )
    return extraction
