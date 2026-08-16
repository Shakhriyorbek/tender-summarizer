"""Сборка приложения: lifespan, роутеры, глобальный обработчик ошибок."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.clients.llm_client import close_llm_client, initialize_llm_client
from app.routers.summaries import summaries

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Поднимает клиент модели на старте и закрывает на остановке."""
    initialize_llm_client()
    yield
    await close_llm_client()


app = FastAPI(
    title="Tender Summarizer",
    description=(
        "Извлекает сумму контракта, сроки, требования к исполнителю и штрафы "
        "из PDF документации о закупке. Каждое значение сопровождается дословной "
        "цитатой, и цитата проверяется по тексту документа."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(summaries, prefix="/api/v1/summaries", tags=["summaries"])


@app.get("/health", tags=["ops"])
async def health() -> dict[str, str]:
    """Проверка живости."""
    return {"status": "ok"}


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    """Отдаёт наружу голую ошибку — трейсы наружу не уходят никогда."""
    logger.exception("необработанная ошибка", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Internal Server Error"})
