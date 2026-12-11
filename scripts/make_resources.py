"""Создаёт файлы оформления приложения: app/resources/app_icon.png (значок) и logo.png (логотип).

Значок и логотип — собственные: монограмма «П» в цветах руководства по стилю (чёрный, серый,
белый) и надпись «Партнёры». Файлы можно заменить любыми другими с теми же именами,
код приложения (app/ui/style.py) при этом менять не нужно.

Запуск:  uv run python scripts/make_resources.py
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false;default.warning=false")

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.ui import style  # noqa: E402

RESOURCES_DIR = ROOT / "app" / "resources"
ACCENT = QColor("#262626")
ACCENT_LIGHT = QColor(style.COLOR_BORDER)
LIGHT = QColor(style.COLOR_BACKGROUND)
TEXT = QColor(style.COLOR_TEXT)
CAPTION = QColor(style.COLOR_TEXT_MUTED)


def draw_monogram(painter: QPainter, rect: QRectF, letter: str) -> None:
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ACCENT)
    painter.drawRoundedRect(rect, rect.width() * 0.22, rect.width() * 0.22)
    painter.setBrush(ACCENT_LIGHT)
    painter.drawEllipse(
        rect.center().x() - rect.width() * 0.05,
        rect.top() + rect.height() * 0.12,
        rect.width() * 0.34,
        rect.width() * 0.34,
    )
    font = QFont("Helvetica Neue")
    font.setBold(True)
    font.setPixelSize(int(rect.height() * 0.62))
    painter.setFont(font)
    painter.setPen(LIGHT)
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, letter)


def make_icon() -> None:
    image = QImage(256, 256, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    draw_monogram(painter, QRectF(8, 8, 240, 240), "П")
    painter.end()
    image.save(str(RESOURCES_DIR / "app_icon.png"))


def make_logo() -> None:
    image = QImage(520, 120, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    draw_monogram(painter, QRectF(4, 4, 112, 112), "П")
    painter.setPen(TEXT)
    title_font = QFont("Helvetica Neue")
    title_font.setBold(True)
    title_font.setPixelSize(52)
    painter.setFont(title_font)
    painter.drawText(QRectF(136, 8, 380, 64), Qt.AlignmentFlag.AlignVCenter, "Партнёры")
    caption_font = QFont("Helvetica Neue")
    caption_font.setPixelSize(26)
    painter.setFont(caption_font)
    painter.setPen(CAPTION)
    painter.drawText(QRectF(138, 70, 380, 40), Qt.AlignmentFlag.AlignVCenter, "CRM для менеджеров")
    painter.end()
    image.save(str(RESOURCES_DIR / "logo.png"))


def main() -> int:
    application = QGuiApplication.instance() or QGuiApplication(sys.argv)
    RESOURCES_DIR.mkdir(parents=True, exist_ok=True)
    make_icon()
    make_logo()
    print(f"Файлы оформления записаны в {RESOURCES_DIR}")
    del application
    return 0


if __name__ == "__main__":
    sys.exit(main())
