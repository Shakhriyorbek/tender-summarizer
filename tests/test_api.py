"""Тесты эндпоинта.

Разделены намеренно. Проверки отказов не трогают модель и гоняются всегда —
это самая частая часть в проде и самая дешёвая в тестах. Полный проход с
реальным вызовом модели требует ключа и пропускается без него.
"""

import os

import pytest
from fastapi.testclient import TestClient

from app.main import app
from tests.fixtures.build_pdf import build_scanned_pdf, build_tender_pdf

client = TestClient(app)

_URL = "/api/v1/summaries/"


def test_health() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# ── Отказы: без модели, гоняются всегда ───────────────────────────────────────


def test_rejects_non_pdf_content_type() -> None:
    response = client.post(
        _URL,
        files={"file": ("notes.txt", b"just text", "text/plain")},
    )
    assert response.status_code == 415


def test_rejects_file_that_only_pretends_to_be_pdf() -> None:
    # content-type правильный, содержимое — нет. Проверяем сигнатуру.
    response = client.post(
        _URL,
        files={"file": ("fake.pdf", b"PK\x03\x04 this is a zip", "application/pdf")},
    )
    assert response.status_code == 415


def test_rejects_empty_file() -> None:
    response = client.post(_URL, files={"file": ("empty.pdf", b"", "application/pdf")})
    assert response.status_code == 415


def test_rejects_oversized_file(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import settings

    monkeypatch.setattr(settings, "max_upload_bytes", 100)
    payload = b"%PDF-" + b"0" * 500
    response = client.post(_URL, files={"file": ("big.pdf", payload, "application/pdf")})
    assert response.status_code == 413


def test_rejects_scan_without_text_layer() -> None:
    """Скан отбраковывается до вызова модели — платить за него незачем."""
    response = client.post(
        _URL,
        files={"file": ("scan.pdf", build_scanned_pdf(), "application/pdf")},
    )
    assert response.status_code == 422
    assert "текстов" in response.json()["detail"].lower()


# ── Полный проход: нужен ключ ─────────────────────────────────────────────────


@pytest.mark.skipif(
    not os.getenv("ANTHROPIC_API_KEY"),
    reason="нужен ANTHROPIC_API_KEY — тест делает реальный вызов модели",
)
def test_full_extraction_on_fixture_document() -> None:
    """Прогон целиком на сгенерированном документе с известным содержимым.

    Эталонного текста ответа тут нет и быть не может. Проверяем инварианты:
    сумма извлеклась, она подтверждена цитатой, и цитата указывает на страницу.
    """
    pdf = build_tender_pdf()
    if pdf is None:
        pytest.skip("в системе не нашлось шрифта с кириллицей")

    response = client.post(_URL, files={"file": ("tender.pdf", pdf, "application/pdf")})
    assert response.status_code == 200, response.text

    body = response.json()

    amount = body["contract_amount"]
    assert amount["value"] == pytest.approx(1_234_567.89)
    assert amount["verified"] is True
    assert amount["page"] == 1

    # Срок задан периодом, а не датой — дат в документе нет, и выдумывать их
    # модель не должна.
    deadlines = body["deadlines"]
    assert deadlines["duration_days"] == 30
    assert deadlines["start"] is None
    assert deadlines["end"] is None

    # Штраф в виде ставки должен приехать процентом, а не суммой.
    rates = [p["rate_percent"] for p in body["penalties"] if p["rate_percent"] is not None]
    assert pytest.approx(0.1) in rates

    assert body["meta"]["pages"] == 1
    assert body["meta"]["pages_sent"] == 1
