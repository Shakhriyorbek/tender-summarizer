"""Проверка всего, что заявила модель. Без единого обращения к модели.

Здесь код отвечает на два вопроса:

1. Цитата, которую привела модель, реально есть в документе?
2. Число, которое она положила в поле, совпадает с числом в её же цитате?

Первое ловит выдуманные ссылки. Второе — ошибку подороже: модель нашла нужный
абзац и переврала цифру, пока переписывала её в ответ.

Самая важная строчка в файле — проверка `evidence is None` в find_evidence.
Отсутствующая цитата и выдуманная цитата — это две разные ошибки, и поиск
подстроки ловит только вторую. None пройдёт любую проверку на вхождение, так
что без отдельной ветки значение вообще без доказательства уедет пользователю
неотличимым от подтверждённого.
"""

import re
import unicodedata

from app.schemas.summary import (
    DeadlineField,
    LLMExtraction,
    MoneyField,
    Penalty,
    Requirement,
)

# Всё, что выглядит одинаково, а байтами различается. В русских документах
# этого добра хватает: неразрывные пробелы внутри чисел, три вида тире,
# ёлочки рядом с типографскими кавычками.
_SPACE_CHARS = "     \t"
_QUOTE_CHARS = "«»„“”‟‘’‚‛\"'"
_DASH_CHARS = "‐‑‒–—―−"

# Число с возможными пробелами-разделителями разрядов и запятой как дробной.
_NUMBER_RE = re.compile(r"\d[\d\s   ]*(?:[.,]\d+)?")

_MULTIPLIERS: tuple[tuple[str, float], ...] = (
    ("млрд", 1_000_000_000.0),
    ("миллиард", 1_000_000_000.0),
    ("млн", 1_000_000.0),
    ("миллион", 1_000_000.0),
    ("тыс", 1_000.0),
)

# Копейки. Числа, различающиеся меньше чем на это, считаем одним и тем же.
_MONEY_TOLERANCE = 0.01


def normalize(text: str) -> str:
    """Приводит текст к виду, в котором его можно честно сравнивать.

    Без этого корректные цитаты отваливаются пачками: документ пишет число
    через неразрывный пробел, модель переписывает через обычный, поиск
    подстроки не находит, и мы выбрасываем правильное значение.
    """
    text = unicodedata.normalize("NFKC", text)
    for char in _SPACE_CHARS:
        text = text.replace(char, " ")
    for char in _QUOTE_CHARS:
        text = text.replace(char, '"')
    for char in _DASH_CHARS:
        text = text.replace(char, "-")
    text = text.replace("ё", "е").replace("Ё", "Е")
    return re.sub(r"\s+", " ", text).strip().lower()


def find_evidence(evidence: str | None, normalized_pages: dict[int, str]) -> int | None:
    """Ищет цитату по страницам и возвращает номер найденной.

    None означает, что цитата не подтвердилась: её либо не привели вовсе, либо
    её нет в документе. Оба случая одинаково плохи, и различать их в ответе
    незачем — важно, что значению верить нельзя.
    """
    if evidence is None or not evidence.strip():
        return None

    needle = normalize(evidence)
    if not needle:
        return None

    for page_number, page_text in normalized_pages.items():
        if needle in page_text:
            return page_number
    return None


def extract_numbers(text: str) -> list[float]:
    """Вытаскивает все числа из текста по русским правилам записи.

    Понимает `1 234 567,89`, `1234567.89` и `1,2 млн`. Слово-множитель после
    числа домножает его, так что `1,2 млн` читается как 1200000.
    """
    numbers: list[float] = []
    for match in _NUMBER_RE.finditer(text):
        raw = match.group()
        cleaned = re.sub(r"[\s   ]", "", raw).replace(",", ".")
        try:
            value = float(cleaned)
        except ValueError:
            continue

        tail = text[match.end() : match.end() + 24].lower()
        for word, factor in _MULTIPLIERS:
            if word in tail:
                value *= factor
                break
        numbers.append(value)
    return numbers


def parse_money(text: str | None) -> float | None:
    """Возвращает первое число из текста или None, если чисел нет."""
    if not text:
        return None
    numbers = extract_numbers(text)
    return numbers[0] if numbers else None


def values_agree(model_value: float | None, evidence: str | None) -> bool:
    """Сверяет значение из поля с числами в цитате, которую привела сама модель.

    Модель умеет найти правильное предложение и ошибиться в цифре, перенося её
    в структурированное поле. Это ловится без второго вызова модели: достаточно
    распарсить числа из её же цитаты и поискать среди них заявленное значение.

    Годится любое число из цитаты, потому что в живом предложении их обычно
    несколько: «цена 1 234 567,89 руб., в том числе НДС 20%».

    False возвращаем только когда в цитате числа есть, но нужного среди них нет.
    Нет значения или нет цитаты — противоречия нет, придираться не к чему.
    """
    if model_value is None or not evidence:
        return True

    candidates = extract_numbers(evidence)
    if not candidates:
        return True

    return any(
        abs(candidate - model_value) <= _MONEY_TOLERANCE
        or (model_value != 0 and abs(candidate - model_value) / abs(model_value) < 1e-6)
        for candidate in candidates
    )


def build_verified_summary(
    extraction: LLMExtraction,
    pages: dict[int, str],
) -> tuple[MoneyField, DeadlineField, list[Requirement], list[Penalty], list[str]]:
    """Прогоняет сырое извлечение через все проверки и собирает публичные поля.

    Возвращает четыре проверенных поля и список предупреждений обо всём, что
    подтвердить не удалось.
    """
    normalized_pages = {number: normalize(text) for number, text in pages.items()}
    warnings: list[str] = []

    # ── Сумма контракта: цитата должна найтись и содержать заявленное число
    amount = extraction.contract_amount
    amount_page = find_evidence(amount.evidence, normalized_pages)
    amount_verified = amount_page is not None

    if amount.value is not None and not amount_verified:
        warnings.append(
            "contract_amount: цитата не найдена в тексте документа, значение не подтверждено"
        )
    if amount_verified and not values_agree(amount.value, amount.evidence):
        amount_verified = False
        warnings.append(
            "contract_amount: значение расходится с числом в приведённой цитате, "
            "значение не подтверждено"
        )

    contract_amount = MoneyField(
        value=amount.value,
        currency=amount.currency,
        evidence=amount.evidence,
        page=amount_page,
        verified=amount_verified,
    )

    # ── Сроки
    deadline = extraction.deadlines
    deadline_page = find_evidence(deadline.evidence, normalized_pages)
    if deadline.raw is not None and deadline_page is None:
        warnings.append(
            "deadlines: цитата не найдена в тексте документа, значение не подтверждено"
        )

    deadlines = DeadlineField(
        duration_days=deadline.duration_days,
        start=deadline.start,
        end=deadline.end,
        raw=deadline.raw,
        evidence=deadline.evidence,
        page=deadline_page,
        verified=deadline_page is not None,
    )

    # ── Требования
    requirements: list[Requirement] = []
    for index, item in enumerate(extraction.requirements):
        page = find_evidence(item.evidence, normalized_pages)
        if page is None:
            warnings.append(
                f"requirements[{index}]: цитата не найдена в тексте документа, "
                "значение не подтверждено"
            )
        requirements.append(
            Requirement(
                text=item.text,
                evidence=item.evidence,
                page=page,
                verified=page is not None,
            )
        )

    # ── Штрафы
    penalties: list[Penalty] = []
    for index, item in enumerate(extraction.penalties):
        page = find_evidence(item.evidence, normalized_pages)
        verified = page is not None
        if not verified:
            warnings.append(
                f"penalties[{index}]: цитата не найдена в тексте документа, "
                "значение не подтверждено"
            )
        elif not values_agree(item.amount, item.evidence):
            verified = False
            warnings.append(
                f"penalties[{index}]: сумма расходится с числом в приведённой цитате, "
                "значение не подтверждено"
            )
        penalties.append(
            Penalty(
                basis=item.basis,
                amount=item.amount,
                rate_percent=item.rate_percent,
                per=item.per,
                raw=item.raw,
                evidence=item.evidence,
                page=page,
                verified=verified,
            )
        )

    return contract_amount, deadlines, requirements, penalties, warnings
