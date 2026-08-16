"""Настройки сервиса. Читаются из окружения один раз при импорте."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Конфигурация. Всё переопределяется через .env или переменные окружения."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str = ""
    llm_model: str = "claude-opus-5"
    llm_effort: str = "medium"
    llm_max_tokens: int = 16000
    llm_timeout_seconds: float = 300.0

    max_upload_bytes: int = 20 * 1024 * 1024
    max_pages_to_llm: int = 12
    min_chars_per_page: int = 120

    # Слова, по которым предфильтр выбирает страницы для отправки в модель.
    # Держу их здесь, а не в коде сервиса: это то, что придётся править чаще
    # всего, когда пойдут реальные документы с непривычными формулировками.
    prefilter_keywords: tuple[str, ...] = (
        "цена",
        "стоимость",
        "сумма",
        "срок",
        "штраф",
        "пеня",
        "неустойк",
        "требовани",
        "исполнител",
        "ответственност",
    )


settings = Settings()
