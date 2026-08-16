"""Чтение PDF и отбор страниц. Модель тут не участвует."""

import io
import logging

import pdfplumber

from app.config import settings
from app.exceptions import NoTextLayerError, PdfParseError

logger = logging.getLogger(__name__)

# Сколько соседних страниц захватывать вокруг найденной. Единица, потому что
# сумма и уточняющее её предложение регулярно оказываются по разные стороны
# разрыва страницы.
_NEIGHBOUR_WINDOW = 1


def extract_pages(data: bytes) -> dict[int, str]:
    """Достаёт текст постранично. Ключ — номер страницы с единицы.

    Взял pdfplumber, а не pypdf: в закупочной документации почти всё свёрстано
    таблицами, и pdfplumber держит их заметно лучше. Он медленнее, но здесь
    важнее не потерять текст.
    """
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            # На странице без текстовых объектов extract_text() вернёт None,
            # и дальше всё посыплется на первой же строковой операции.
            return {
                number: (page.extract_text() or "")
                for number, page in enumerate(pdf.pages, start=1)
            }
    except PdfParseError:
        raise
    except Exception as exc:
        raise PdfParseError(f"Не удалось прочитать PDF: {exc}") from exc


def assert_has_text_layer(pages: dict[int, str]) -> None:
    """Отбраковывает сканы до того, как мы заплатим за вызов модели.

    Скан вместо документа — обычное дело, и отправлять его в модель бессмысленно:
    промпт уйдёт пустой, а ответ будет выдуман целиком. Честнее упасть здесь.
    """
    if not pages:
        raise NoTextLayerError("В документе нет страниц.")

    total_chars = sum(len(text) for text in pages.values())
    average = total_chars / len(pages)
    if average < settings.min_chars_per_page:
        raise NoTextLayerError(
            f"В документе нет текстового слоя (в среднем {average:.0f} символов на "
            f"страницу). Похоже на скан — OCR не поддерживается."
        )


def select_relevant_pages(pages: dict[int, str]) -> tuple[dict[int, str], list[str]]:
    """Выбирает страницы, которые есть смысл отправлять в модель.

    Документация закупки бывает на полтораста страниц, а цена, сроки и штрафы
    почти никогда не в начале. Поэтому «первые N страниц» — плохой вариант: он
    надёжно выбрасывает ровно то, что спрашивают. Отбираем по ключевым словам
    с захватом соседей: дёшево и попадает в нужные разделы.

    Возвращает отобранные страницы и список предупреждений о том, что осталось
    за бортом.
    """
    warnings: list[str] = []

    if len(pages) <= settings.max_pages_to_llm:
        return pages, warnings

    lowered = {number: text.lower() for number, text in pages.items()}
    hits = {
        number
        for number, text in lowered.items()
        if any(keyword in text for keyword in settings.prefilter_keywords)
    }

    if not hits:
        selected = dict(list(pages.items())[: settings.max_pages_to_llm])
        warnings.append(
            "Ни одно ключевое слово предфильтра не совпало; отправлены первые "
            f"{len(selected)} страниц. Значения могли остаться за пределами выборки."
        )
        return selected, warnings

    expanded: set[int] = set()
    for number in hits:
        for offset in range(-_NEIGHBOUR_WINDOW, _NEIGHBOUR_WINDOW + 1):
            neighbour = number + offset
            if neighbour in pages:
                expanded.add(neighbour)

    ordered = sorted(expanded)
    if len(ordered) > settings.max_pages_to_llm:
        warnings.append(
            f"Релевантных страниц {len(ordered)}, отправлено первых "
            f"{settings.max_pages_to_llm}. Часть документа не анализировалась."
        )
        ordered = ordered[: settings.max_pages_to_llm]

    logger.info(
        "предфильтр страниц: всего=%d совпало=%d отправлено=%d",
        len(pages),
        len(hits),
        len(ordered),
    )
    return {number: pages[number] for number in ordered}, warnings


def render_for_prompt(pages: dict[int, str]) -> str:
    """Склеивает страницы в один текст с пометками номеров.

    Пометки нужны, чтобы модель понимала структуру документа. Настоящий номер
    страницы для ответа всё равно берётся из проверки цитат, а не отсюда.
    """
    return "\n\n".join(
        f"[Страница {number}]\n{pages[number]}" for number in sorted(pages)
    )
