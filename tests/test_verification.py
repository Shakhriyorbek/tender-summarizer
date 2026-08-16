"""Тесты детерминированного слоя. Без сети и без модели, поэтому быстрые.

Самый ценный файл в наборе: здесь проверяется код, который решает, пустить
значение от модели пользователю или пометить его как неподтверждённое.
"""

import pytest

from app.services.verification import (
    extract_numbers,
    find_evidence,
    normalize,
    parse_money,
    values_agree,
)

_PAGES = {
    1: "Начальная (максимальная) цена контракта составляет 1 234 567,89 руб.",
    2: "Работы выполняются в течение 30 календарных дней с момента заключения.",
}
_NORMALIZED = {number: normalize(text) for number, text in _PAGES.items()}


# ── Нормализация ──────────────────────────────────────────────────────────────


def test_normalize_collapses_non_breaking_spaces() -> None:
    assert normalize("1 234 567") == normalize("1 234 567")


def test_normalize_unifies_quote_characters() -> None:
    assert normalize('ООО «Ромашка»') == normalize('ООО "Ромашка"')


def test_normalize_unifies_dashes() -> None:
    assert normalize("срок — 30 дней") == normalize("срок - 30 дней")


def test_normalize_folds_yo() -> None:
    assert normalize("учёт") == normalize("учет")


# ── Проверка цитат ────────────────────────────────────────────────────────────


def test_find_evidence_returns_page_for_exact_quote() -> None:
    assert find_evidence("цена контракта составляет 1 234 567,89 руб.", _NORMALIZED) == 1


def test_find_evidence_tolerates_typographic_differences() -> None:
    # То же предложение, но число с неразрывными пробелами.
    quote = "цена контракта составляет 1 234 567,89 руб."
    assert find_evidence(quote, _NORMALIZED) == 1


def test_find_evidence_rejects_fabricated_quote() -> None:
    assert find_evidence("цена контракта составляет 9 999 999,00 руб.", _NORMALIZED) is None


def test_find_evidence_treats_none_as_failure() -> None:
    """Отсутствующая цитата должна проваливать проверку, а не пропускать её.

    Ровно этот случай поиск подстроки не ловит сам по себе: None — это не
    «в документе нет», это «утверждения не было». Без отдельной ветки такое
    значение прошло бы как подтверждённое.
    """
    assert find_evidence(None, _NORMALIZED) is None


@pytest.mark.parametrize("empty", ["", "   ", "\n\t "])
def test_find_evidence_treats_blank_as_failure(empty: str) -> None:
    assert find_evidence(empty, _NORMALIZED) is None


# ── Разбор денег ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1 234 567,89 руб.", 1_234_567.89),
        ("1 234 567,89 руб.", 1_234_567.89),
        ("1234567.89", 1_234_567.89),
        ("1,2 млн руб.", 1_200_000.0),
        ("850 тыс. рублей", 850_000.0),
        ("2 млрд", 2_000_000_000.0),
    ],
)
def test_parse_money_handles_russian_formats(text: str, expected: float) -> None:
    assert parse_money(text) == pytest.approx(expected)


def test_parse_money_returns_none_without_a_number() -> None:
    assert parse_money("цена договора определяется сторонами") is None


def test_extract_numbers_finds_every_figure() -> None:
    numbers = extract_numbers("цена 1 234 567,89 руб., в том числе НДС 20%")
    assert 1_234_567.89 in numbers
    assert 20.0 in numbers


# ── Сверка значения с цитатой ─────────────────────────────────────────────────


def test_values_agree_when_figure_matches_quote() -> None:
    assert values_agree(1_234_567.89, "цена контракта 1 234 567,89 руб.")


def test_values_agree_detects_transcription_error() -> None:
    """Дорогая ошибка: правильный абзац, но цифры переставлены при переносе."""
    assert not values_agree(1_234_576.89, "цена контракта 1 234 567,89 руб.")


def test_values_agree_matches_any_number_in_the_quote() -> None:
    # В живом предложении чисел обычно несколько, и совпадения с любым
    # достаточно. Иначе процент НДС давал бы ложный конфликт.
    assert values_agree(1_234_567.89, "цена 1 234 567,89 руб., в том числе НДС 20%")


def test_values_agree_is_permissive_without_a_value() -> None:
    assert values_agree(None, "цена контракта 1 234 567,89 руб.")


def test_values_agree_is_permissive_when_quote_has_no_numbers() -> None:
    assert values_agree(1000.0, "цена договора определяется сторонами")
