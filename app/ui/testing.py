"""Помощник для автоматических проверок интерфейса: подмена блокирующих диалогов.

MessageRecorder заменяет QMessageBox.exec: окно не блокирует выполнение, а его вид
(значок, заголовок, текст, кнопки) записывается в список messages. Используется в тестах и в
сценарии scripts/screenshots.py; в самом приложении не применяется.
"""

from dataclasses import dataclass, field

from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QMessageBox

ICON_NAMES = {
    QMessageBox.Icon.Critical: "Error",
    QMessageBox.Icon.Warning: "Warning",
    QMessageBox.Icon.Information: "Information",
    QMessageBox.Icon.Question: "Question",
}


@dataclass
class ShownMessage:
    kind: str
    title: str
    text: str
    buttons: list[str]
    picture: QPixmap | None = None


@dataclass
class MessageRecorder:
    """Записывает показанные сообщения; confirm определяет ответ на вопросы «Да/Нет»."""

    confirm: bool = True
    capture_pictures: bool = False
    messages: list[ShownMessage] = field(default_factory=list)
    original_exec: object = None

    def __enter__(self) -> "MessageRecorder":
        self.original_exec = QMessageBox.exec
        recorder = self

        def patched_exec(box: QMessageBox) -> int:
            return recorder.fake_exec(box)

        QMessageBox.exec = patched_exec
        return self

    def __exit__(self, *exc_info) -> None:
        QMessageBox.exec = self.original_exec

    def fake_exec(self, box: QMessageBox) -> int:
        picture = self.grab_picture(box) if self.capture_pictures else None
        buttons = [button.text() for button in box.buttons()]
        self.messages.append(
            ShownMessage(
                kind=ICON_NAMES.get(box.icon(), "Other"),
                title=box.property("dialogTitle") or box.windowTitle(),
                text=box.text(),
                buttons=buttons,
                picture=picture,
            )
        )
        if box.standardButtons() & QMessageBox.StandardButton.Yes:
            answer = (
                QMessageBox.StandardButton.Yes if self.confirm else QMessageBox.StandardButton.No
            )
            return int(answer.value)
        return int(QMessageBox.StandardButton.Ok.value)

    def grab_picture(self, box: QMessageBox) -> QPixmap:
        box.show()
        QApplication.processEvents()
        picture = box.grab()
        box.hide()
        return picture

    def kinds(self) -> list[str]:
        return [message.kind for message in self.messages]

    def last(self) -> ShownMessage:
        return self.messages[-1]
