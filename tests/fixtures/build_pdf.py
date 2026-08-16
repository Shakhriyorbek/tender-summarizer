"""Генератор тестовых PDF.

Бинарники в репозиторий не кладу — фикстуры собираются кодом. Заодно видно,
что именно лежит в тестовом документе, и его легко поправить.

С кириллицей в reportlab есть нюанс: встроенные шрифты её не умеют, нужен TTF.
Ищем подходящий среди системных; если не нашли — тест, который его требует,
корректно пропускается.
"""

import io
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

_FONT_NAME = "FixtureCyrillic"

# Где обычно лежат шрифты с кириллицей на разных системах.
_FONT_CANDIDATES = (
    Path("C:/Windows/Fonts/arial.ttf"),
    Path("C:/Windows/Fonts/calibri.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path("/usr/share/fonts/TTF/DejaVuSans.ttf"),
    Path("/Library/Fonts/Arial.ttf"),
    Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
)

TENDER_TEXT = [
    "ДОКУМЕНТАЦИЯ О ЗАКУПКЕ",
    "",
    "1. Предмет закупки",
    "Выполнение работ по техническому обслуживанию оборудования.",
    "",
    "2. Цена контракта",
    "Начальная (максимальная) цена контракта составляет 1 234 567,89 руб.",
    "Цена включает все налоги, сборы и транспортные расходы.",
    "",
    "3. Сроки выполнения",
    "Работы выполняются в течение 30 календарных дней с момента заключения контракта.",
    "",
    "4. Требования к исполнителю",
    "Исполнитель должен иметь действующий допуск СРО на выполнение указанных работ.",
    "Опыт выполнения аналогичных работ не менее двух лет.",
    "",
    "5. Ответственность сторон",
    "За каждый день просрочки исполнения обязательств начисляется пеня",
    "в размере 0,1% от цены контракта.",
    "За неисполнение обязательств взыскивается штраф в размере 50 000,00 руб.",
]


def _register_font() -> str | None:
    """Регистрирует первый найденный кириллический шрифт.

    Возвращает имя шрифта или None, если ничего подходящего в системе нет.
    """
    for path in _FONT_CANDIDATES:
        if path.exists():
            try:
                pdfmetrics.registerFont(TTFont(_FONT_NAME, str(path)))
                return _FONT_NAME
            except Exception:
                continue
    return None


def build_tender_pdf() -> bytes | None:
    """Собирает PDF с текстом закупки. None, если кириллического шрифта нет."""
    font = _register_font()
    if font is None:
        return None

    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.setFont(font, 11)

    _, height = A4
    y = height - 60
    for line in TENDER_TEXT:
        pdf.drawString(50, y, line)
        y -= 18

    pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def build_scanned_pdf() -> bytes:
    """Собирает PDF без текстового слоя — имитация скана.

    Просто пустая страница: pdfplumber не найдёт на ней ни одного символа,
    ровно как в отсканированном документе.
    """
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
