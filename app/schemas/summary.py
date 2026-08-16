"""Модели ответа и отдельная схема, которую заполняет модель.

Здесь намеренно два набора моделей, и это главное решение во всём проекте.

LLM* — то, что просим у модели. Значение плюс дословная цитата, и всё. Ни
поля verified, ни номера страницы там нет. Если положить verified в схему,
модель просто проставит true везде, и вся затея теряет смысл: подтверждение
должен считать код, а не тот, кого проверяют.

Второй набор — то, что сервис отдаёт наружу. Те же поля плюс verified и page,
которые проставляет verification.py после проверки цитат.

У LLM*-моделей нет значений по умолчанию: все поля обязательные, а там где
значения в документе может не быть — nullable. Так модель может честно сказать
«в документе этого нет», не придумывая ничего.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# ── Что возвращает модель ─────────────────────────────────────────────────────


class LLMMoney(BaseModel):
    """Денежная сумма, как её прочитала модель."""

    value: float | None = Field(description="Число без разделителей. Null, если в документе нет.")
    currency: str | None = Field(description="Код валюты, например RUB. Null, если не указана.")
    evidence: str | None = Field(description="Дословное предложение с этой суммой.")


class LLMDeadline(BaseModel):
    """Срок. В закупках это чаще период, а не дата."""

    duration_days: int | None = Field(description="Длительность в днях, если срок задан периодом.")
    start: str | None = Field(description="Дата начала в ISO, если прямо названа.")
    end: str | None = Field(description="Дата окончания в ISO, если прямо названа.")
    raw: str | None = Field(description="Формулировка срока как в документе.")
    evidence: str | None = Field(description="Дословное предложение со сроком.")


class LLMRequirement(BaseModel):
    """Одно требование к исполнителю."""

    text: str = Field(description="Требование одним коротким предложением.")
    evidence: str | None = Field(description="Дословное предложение с этим требованием.")


class LLMPenalty(BaseModel):
    """Один штраф. Часто это ставка и база, а не фиксированная сумма."""

    basis: str = Field(description="За что начисляется.")
    amount: float | None = Field(description="Фиксированная сумма, если штраф задан суммой.")
    rate_percent: float | None = Field(description="Ставка в процентах, если задан процентом.")
    per: str | None = Field(description="За что начисляется ставка, например 'день'.")
    raw: str | None = Field(description="Формулировка штрафа как в документе.")
    evidence: str | None = Field(description="Дословное предложение со штрафом.")


class LLMExtraction(BaseModel):
    """Полная структура, которую модель должна заполнить."""

    contract_amount: LLMMoney
    deadlines: LLMDeadline
    requirements: list[LLMRequirement]
    penalties: list[LLMPenalty]


# ── Что отдаёт сервис ─────────────────────────────────────────────────────────

_RESPONSE_CONFIG = ConfigDict(frozen=True)


class MoneyField(BaseModel):
    """Сумма контракта вместе с результатом проверки."""

    model_config = _RESPONSE_CONFIG

    value: float | None = None
    currency: str | None = None
    evidence: str | None = None
    page: int | None = None
    verified: bool = False


class DeadlineField(BaseModel):
    """Срок вместе с результатом проверки."""

    model_config = _RESPONSE_CONFIG

    duration_days: int | None = None
    start: str | None = None
    end: str | None = None
    raw: str | None = None
    evidence: str | None = None
    page: int | None = None
    verified: bool = False


class Requirement(BaseModel):
    """Требование к исполнителю вместе с результатом проверки."""

    model_config = _RESPONSE_CONFIG

    text: str
    evidence: str | None = None
    page: int | None = None
    verified: bool = False


class Penalty(BaseModel):
    """Штраф вместе с результатом проверки."""

    model_config = _RESPONSE_CONFIG

    basis: str
    amount: float | None = None
    rate_percent: float | None = None
    per: str | None = None
    raw: str | None = None
    evidence: str | None = None
    page: int | None = None
    verified: bool = False


class SummaryMeta(BaseModel):
    """Сколько прочитали, сколько отправили в модель и сколько это заняло."""

    model_config = _RESPONSE_CONFIG

    pages: Annotated[int, Field(ge=0)]
    chars_extracted: Annotated[int, Field(ge=0)]
    pages_sent: Annotated[int, Field(ge=0)]
    model: str
    elapsed_seconds: float


class SummaryResponse(BaseModel):
    """Ответ сервиса: значения, откуда они взяты и всё, что не подтвердилось."""

    model_config = _RESPONSE_CONFIG

    contract_amount: MoneyField
    deadlines: DeadlineField
    requirements: list[Requirement]
    penalties: list[Penalty]
    warnings: list[str]
    meta: SummaryMeta


class ErrorResponse(BaseModel):
    """Единый формат ошибки."""

    model_config = _RESPONSE_CONFIG

    detail: str
    code: Literal[
        "unsupported_file_type",
        "file_too_large",
        "pdf_parse_error",
        "no_text_layer",
        "llm_unavailable",
        "llm_output_error",
        "internal_error",
    ]
