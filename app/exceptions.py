"""Свои исключения.

Сервисы бросают их, роутер ловит и переводит в HTTP-коды. Смысл разделения в
том, чтобы в services/ не было ни одного импорта из fastapi.
"""


class TenderSummarizerError(Exception):
    """Базовый класс для всех ошибок, которые сервис бросает осознанно."""


class UnsupportedFileTypeError(TenderSummarizerError):
    """Загрузили не PDF."""


class FileTooLargeError(TenderSummarizerError):
    """Файл больше разрешённого размера."""


class PdfParseError(TenderSummarizerError):
    """PDF не открылся или битый."""


class NoTextLayerError(TenderSummarizerError):
    """В PDF нет текстового слоя — скорее всего это скан."""


class LLMUnavailableError(TenderSummarizerError):
    """До модели не достучались: сеть, таймаут, лимит или отказ."""


class LLMOutputError(TenderSummarizerError):
    """Модель ответила, но ответ не лезет в схему."""
