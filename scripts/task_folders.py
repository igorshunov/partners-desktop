"""Задания курса и их папки в репозитории: «Учебная практика/учебная практика_<дата>/<название>».

Дата в имени папки — дата «Открыто с» задания (ДД.ММ.ГГГГ). Символы, недопустимые в именах
файлов (/ \\ : * ? " < > |), заменены пробелом. Модуль используется сценарием со снимками
экрана, прогоном проверок (scripts/build_proofs.py) и проверкой структуры репозитория.

В README вывод команд не набирается руками: между маркерами
    <!-- вывод: имя-файла [голова=N] [хвост=M] -->
    <!-- /вывод -->
render_all() подставляет настоящее содержимое файла результата (целиком или первые N и
последние M строк). Запуск:  uv run python scripts/task_folders.py [README ...]
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRACTICE_DIR = ROOT / "Учебная практика"

# (номер задания в Moodle, точное название, дата «Открыто с»)
TASKS = (
    (59883, "Проектирование базы данных (3NF) и ER-диаграмма", "07.09.2026"),
    (59884, "Написание DDL-скрипта (База данных в коде)", "07.09.2026"),
    (59885, "Подготовка данных и импорт (ETL)", "07.09.2026"),
    (59886, "Разработка проверочных SQL-запросов (Эмуляция бэкенда)", "07.09.2026"),
    (68798, "Разработка ядра бизнес-логики (Расчет скидки)", "14.09.2026"),
    (68799, "Интеграция с БД и агрегация данных (SQL + Backend)", "14.09.2026"),
    (68800, "Разработка интерфейса (UI) по руководству по стилю", "14.09.2026"),
    (68801, "Наполнение интерфейса, отладка и стресс-тестирование", "14.09.2026"),
    (68802, "Проектирование многооконной архитектуры и навигации", "21.09.2026"),
    (68803, "Разработка формы добавления/редактирования партнера", "21.09.2026"),
    (68804, "Интеграция формы с БД (CRUD-операции и обновление UI)", "21.09.2026"),
    (68805, "Обработка исключений и интерактивные уведомления (UX/UI)", "21.09.2026"),
    (68806, "Разработка интерфейса истории реализации продукции", "28.09.2026"),
    (68807, "Разработка ядра алгоритма расчета материалов", "28.09.2026"),
    (68808, "Интеграция метода расчета и комплексное тестирование", "28.09.2026"),
    (68809, "Модульное тестирование (Unit Testing) и аудит безопасности", "28.09.2026"),
    (68810, "Инфраструктура данных и ETL (База данных в 3NF)", "05.10.2026"),
    (68811, "Реализация ядра бизнес-логики (Расчеты и алгоритмы)", "05.10.2026"),
    (68812, "Разработка UI, навигации и CRUD-форм", "05.10.2026"),
    (68813, "Автоматизированное тестирование, аудит безопасности и UX", "05.10.2026"),
)


def folder_name(title: str) -> str:
    """Название задания как имя папки: запрещённые символы заменены пробелом."""
    return re.sub(r'[\\/:*?"<>|]', " ", title)


def task_folder(task_id: int) -> Path:
    for identifier, title, opens in TASKS:
        if identifier == task_id:
            return PRACTICE_DIR / f"учебная практика_{opens}" / folder_name(title)
    raise KeyError(task_id)


def all_task_folders() -> dict[int, Path]:
    return {identifier: task_folder(identifier) for identifier, _, _ in TASKS}


OUTPUT_BLOCK = re.compile(
    r"<!-- вывод: (?P<name>\S+?)(?P<options>(?: (?:голова|хвост)=\d+)*) -->\n.*?<!-- /вывод -->",
    re.DOTALL,
)
OPTION = re.compile(r"(голова|хвост)=(\d+)")


def excerpt(text: str, head: int | None, tail: int | None) -> str:
    """Весь текст или первые head и последние tail строк с многоточием между ними."""
    lines = text.rstrip("\n").splitlines()
    if head is None or tail is None or len(lines) <= head + tail + 1:
        return "\n".join(lines)
    return "\n".join([*lines[:head], "...", *lines[-tail:]])


def render_block(match: re.Match, folder: Path) -> str:
    options = dict(OPTION.findall(match.group("options")))
    source = folder / match.group("name")
    body = excerpt(
        source.read_text(encoding="utf-8"),
        int(options["голова"]) if "голова" in options else None,
        int(options["хвост"]) if "хвост" in options else None,
    )
    header = f"<!-- вывод: {match.group('name')}{match.group('options')} -->"
    return f"{header}\n```console\n{body}\n```\n<!-- /вывод -->"


def render_text(text: str, folder: Path) -> str:
    """Подставить файлы результатов во все блоки «вывод» текста README."""
    return OUTPUT_BLOCK.sub(lambda match: render_block(match, folder), text)


def readme_files() -> list[Path]:
    task_readmes = (folder / "README.md" for folder in all_task_folders().values())
    return [ROOT / "README.md", ROOT / "data" / "README.md", *task_readmes]


def render_all(only: list[Path] | None = None) -> list[Path]:
    """Обновить README (все или только перечисленные); вернуть те, что изменились.

    Если блок ссылается на несуществующий файл результата, этот README пропускается с
    предупреждением, остальные обновляются.
    """
    changed = []
    for readme in only or readme_files():
        old = readme.read_text(encoding="utf-8")
        try:
            new = render_text(old, readme.parent)
        except FileNotFoundError as error:
            print(f"Пропущен {readme.parent.name}: нет файла {error.filename}", file=sys.stderr)
            continue
        if new != old:
            readme.write_text(new, encoding="utf-8")
            changed.append(readme)
    return changed


if __name__ == "__main__":
    updated = render_all([Path(name).resolve() for name in sys.argv[1:]] or None)
    print(f"README с обновлённым выводом: {len(updated)}")
    sys.exit(0)
