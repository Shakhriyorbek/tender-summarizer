"""Оркестрация. Единственное место, где виден весь путь целиком."""

import logging
import time

from app.config import settings
from app.schemas.summary import SummaryMeta, SummaryResponse
from app.services import extraction_service, pdf_service, verification

logger = logging.getLogger(__name__)


async def summarize(data: bytes) -> SummaryResponse:
    """Превращает загруженный PDF в проверенную выжимку.

    Порядок шагов не случайный. Текст достаём первым, потому что проверке цитат
    нужен документ, с чем сверять. Текстовый слой проверяем до вызова модели,
    чтобы не платить за скан. Проверку запускаем после извлечения, чтобы ни одно
    неподтверждённое значение не ушло наружу без пометки.
    """
    started = time.perf_counter()

    pages = pdf_service.extract_pages(data)
    pdf_service.assert_has_text_layer(pages)

    selected, warnings = pdf_service.select_relevant_pages(pages)
    document_text = pdf_service.render_for_prompt(selected)

    extraction = await extraction_service.extract(document_text)

    # Цитаты сверяем со всем документом, а не только с отправленными страницами:
    # правильная цитата должна подтверждаться там, где она есть на самом деле.
    contract_amount, deadlines, requirements, penalties, verify_warnings = (
        verification.build_verified_summary(extraction, pages)
    )

    elapsed = time.perf_counter() - started
    logger.info(
        "выжимка готова: страниц=%d отправлено=%d сумма_подтверждена=%s предупреждений=%d за %.1fs",
        len(pages),
        len(selected),
        contract_amount.verified,
        len(warnings) + len(verify_warnings),
        elapsed,
    )

    return SummaryResponse(
        contract_amount=contract_amount,
        deadlines=deadlines,
        requirements=requirements,
        penalties=penalties,
        warnings=warnings + verify_warnings,
        meta=SummaryMeta(
            pages=len(pages),
            chars_extracted=sum(len(text) for text in pages.values()),
            pages_sent=len(selected),
            model=settings.llm_model,
            elapsed_seconds=round(elapsed, 1),
        ),
    )
