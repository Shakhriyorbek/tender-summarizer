"""HTTP-слой: проверка загрузки и перевод доменных ошибок в статусы."""

import logging

from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.config import settings
from app.exceptions import (
    FileTooLargeError,
    LLMOutputError,
    LLMUnavailableError,
    NoTextLayerError,
    PdfParseError,
    UnsupportedFileTypeError,
)
from app.schemas.summary import SummaryResponse
from app.services.summary_service import summarize

logger = logging.getLogger(__name__)

summaries = APIRouter()

_PDF_CONTENT_TYPES = {"application/pdf", "application/x-pdf"}
_PDF_MAGIC = b"%PDF-"


def _read_upload(file: UploadFile) -> bytes:
    """Проверяет загруженный файл и возвращает его байты.

    Тип и размер проверяем до чтения тела в память, чтобы не платить за
    заведомо неподходящий файл. Заодно смотрим на сигнатуру: content-type
    приходит от клиента и врёт регулярно.
    """
    if file.content_type not in _PDF_CONTENT_TYPES:
        raise UnsupportedFileTypeError(
            f"Ожидается PDF, получен content-type: {file.content_type!r}"
        )

    file.file.seek(0, 2)
    size = file.file.tell()
    file.file.seek(0)

    if size > settings.max_upload_bytes:
        raise FileTooLargeError(
            f"Файл {size} байт превышает лимит {settings.max_upload_bytes} байт."
        )
    if size == 0:
        raise UnsupportedFileTypeError("Файл пустой.")

    data = file.file.read()
    if not data.startswith(_PDF_MAGIC):
        raise UnsupportedFileTypeError("Содержимое файла не похоже на PDF.")
    return data


@summaries.post(
    "/",
    response_model=SummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Извлечь ключевые условия из PDF документации о закупке",
    responses={
        413: {"description": "Файл превышает лимит размера."},
        415: {"description": "Загружен не PDF."},
        422: {"description": "PDF повреждён или не содержит текстового слоя."},
        502: {"description": "Модель недоступна или вернула невалидный ответ."},
    },
)
async def create_summary(file: UploadFile = File(...)) -> SummaryResponse:
    """Извлекает сумму контракта, сроки, требования и штрафы из PDF.

    У каждого значения есть цитата, из которой оно взято, и флаг verified.
    Значение, чью цитату не удалось найти в документе, возвращается с
    verified: false и попадает в warnings, а не выбрасывается. Частичный
    ответ с честной пометкой полезнее и отказа, и уверенной догадки.
    """
    try:
        data = _read_upload(file)
        return await summarize(data)
    except UnsupportedFileTypeError as exc:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(exc)) from exc
    except FileTooLargeError as exc:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, str(exc)) from exc
    except (PdfParseError, NoTextLayerError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except (LLMUnavailableError, LLMOutputError) as exc:
        logger.exception("шаг с моделью не прошёл")
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
