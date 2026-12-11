"""Оформление сверяется с руководством по стилю — снимком Screenshot_2.png (папка задания 68800).

Размеры и цвета из снимка измеряются прямо в тесте и сравниваются с константами app/ui/style.py
и с тем, что рисует приложение: цвет рамки карточки, расстояние между карточками, отступы
текста и скидки от краёв карточки, белый фон.
"""

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from app.ui import style
from app.ui.main_window import MainWindow
from app.ui.partner_card import PartnerCard
from scripts.task_folders import task_folder

GUIDE = task_folder(68800) / "Screenshot_2.png"
DARK_INK = 140
WHITE = QColor("#FFFFFF")
PARTNER = {
    "partner_id": 1,
    "partner_type": "ООО",
    "name": "Вектор",
    "director_name": "Директор Д. Д.",
    "phone": "+7 223 322 22 32",
    "rating": 10,
    "discount_percent": 10,
}


def close_to(color: QColor, expected: str, tolerance: int = 6) -> bool:
    other = QColor(expected)
    return all(
        abs(a - b) <= tolerance
        for a, b in (
            (color.red(), other.red()),
            (color.green(), other.green()),
            (color.blue(), other.blue()),
        )
    )


def frame_runs(image: QImage, x: int) -> list[int]:
    """Номера строк, где в столбце x есть нарисованная линия рамки (не белый пиксель)."""
    rows = [y for y in range(image.height()) if image.pixelColor(x, y).lightness() < 235]
    return [y for index, y in enumerate(rows) if index == 0 or y - rows[index - 1] > 1]


def ink_box(image: QImage, left: int, top: int, right: int, bottom: int):
    """Прямоугольник, занятый тёмными пикселями текста в заданной области."""
    points = [
        (x, y)
        for y in range(top, bottom)
        for x in range(left, right)
        if image.pixelColor(x, y).lightness() < DARK_INK
    ]
    xs, ys = [x for x, _ in points], [y for _, y in points]
    return min(xs), min(ys), max(xs), max(ys)


@pytest.fixture(scope="module")
def guide() -> QImage:
    image = QImage(str(GUIDE))
    assert not image.isNull()
    return image


def guide_card_measures(guide: QImage) -> dict:
    """Измерения первой карточки снимка: рамка, текст названия и скидка."""
    lines = frame_runs(guide, 600)
    top, bottom, next_top = lines[1], lines[2], lines[3]
    # Слева и справа на снимке есть рамка самого окна-макета; рамка карточки — вторая линия.
    row = [x for x in range(guide.width()) if guide.pixelColor(x, 100).lightness() < 235]
    left = row[1]
    right = max(x for x in row if x < 630)
    title = ink_box(guide, left + 5, top + 5, 400, top + 36)
    discount = ink_box(guide, 450, top + 5, right - 5, top + 36)
    return {
        "top": top,
        "left": left,
        "right": right,
        "gap": next_top - bottom - 1,
        "title_left": title[0] - left,
        "discount_right": right - discount[2],
        "title_top": title[1] - top,
        "frame_color": guide.pixelColor(300, top),
    }


def test_guide_frame_color_gap_and_offsets_equal_the_constants(guide):
    measures = guide_card_measures(guide)
    assert close_to(measures["frame_color"], style.COLOR_BORDER)
    assert measures["gap"] == 2 * (style.CARD_GAP // 2) == 14
    assert abs(measures["title_left"] - (style.CARD_PADDING[0] + 2)) <= 1
    assert abs(measures["discount_right"] - (style.CARD_PADDING[2] + 2)) <= 1
    assert guide.pixelColor(5, 5) == WHITE


@pytest.fixture
def card(qapp):
    widget = PartnerCard(PARTNER)
    widget.resize(586, widget.sizeHint().height())
    widget.show()
    QApplication.processEvents()
    return widget


def test_card_frame_and_offsets_in_the_application_match_the_guide(guide, card):
    image = card.grab().toImage()
    measures = guide_card_measures(guide)
    assert close_to(image.pixelColor(300, 0), style.COLOR_BORDER)
    assert close_to(image.pixelColor(300, image.height() - 1), style.COLOR_BORDER)
    assert image.pixelColor(300, image.height() // 2) == WHITE
    title = ink_box(image, 5, 5, 400, 30)
    discount = ink_box(image, 450, 5, image.width() - 5, 30)
    assert abs(title[0] - measures["title_left"]) <= 3
    assert abs((image.width() - 1 - discount[2]) - measures["discount_right"]) <= 3
    assert abs(title[1] - measures["title_top"]) <= 6


def test_card_text_sizes_and_lines_follow_the_guide(card):
    card.ensurePolished()
    assert card.title_label.text() == "ООО | Вектор"
    assert card.director_label.text() == "Директор Д. Д."
    assert card.phone_label.text() == "+7 223 322 22 32"
    assert card.rating_label.text() == "Рейтинг: 10"
    assert card.discount_label.text() == "10%"
    assert card.title_label.geometry().height() >= card.rating_label.geometry().height()
    assert card.discount_label.geometry().right() < card.width() - style.CARD_PADDING[2] + 3


def test_gap_between_cards_in_the_window_matches_the_guide(guide, real_db, messages):
    window = MainWindow()
    window.show()
    QApplication.processEvents()
    image = window.grab().toImage()
    list_rect = window.partner_list.geometry()
    x = list_rect.right() - 60
    rows = [y for y in frame_runs(image, x) if y > list_rect.top()]
    gaps = [rows[i + 1] - rows[i] - 1 for i in range(1, len(rows) - 2, 2)]
    assert gaps
    assert set(gaps) == {guide_card_measures(guide)["gap"]}
    assert image.pixelColor(2, image.height() // 2) == WHITE
    window.close()
