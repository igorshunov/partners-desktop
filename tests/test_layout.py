"""Структура репозитория: 20 папок заданий, README в каждой, рабочие ссылки, копии совпадают."""

import hashlib
import re
from pathlib import Path
from urllib.parse import unquote

import pytest

from app.etl import SOURCE_SETS
from scripts.task_folders import TASKS, all_task_folders, render_text

ROOT = Path(__file__).resolve().parent.parent
LINK_PATTERN = re.compile(r"!?\[[^\]]*\]\(([^)\s]+(?:%28[^)\s]*)?)\)")
MARKDOWN_FILES = [ROOT / "README.md", ROOT / "data" / "README.md"]
MARKDOWN_FILES += sorted(ROOT.glob("Учебная практика/*/*/README.md"))
README_FILES = [*MARKDOWN_FILES[:2], *sorted(ROOT.glob("Учебная практика/*/*/README.md"))]
DOCUMENTS = [*MARKDOWN_FILES, ROOT / "docs" / "sql-injection-audit.md"]
COPIES = (
    (59883, "er.pdf", ROOT / "docs" / "er.pdf"),
    (59884, "schema.sql", ROOT / "db" / "schema.sql"),
    (68810, "schema.sql", ROOT / "db" / "schema.sql"),
    (59886, "queries.sql", ROOT / "db" / "queries.sql"),
    (68809, "аудит-sql-инъекций.md", ROOT / "docs" / "sql-injection-audit.md"),
    (68813, "аудит-sql-инъекций.md", ROOT / "docs" / "sql-injection-audit.md"),
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_there_are_twenty_task_folders_with_readme():
    folders = all_task_folders()
    assert len(folders) == len(TASKS) == 20
    for task_id, folder in folders.items():
        assert (folder / "README.md").is_file(), f"нет README в папке задания {task_id}"


def test_folder_names_follow_the_pattern():
    dates = {opens for _, _, opens in TASKS}
    assert dates == {"07.09.2026", "14.09.2026", "21.09.2026", "28.09.2026", "05.10.2026"}
    for folder in all_task_folders().values():
        assert re.fullmatch(r"учебная практика_\d\d\.\d\d\.\d{4}", folder.parent.name)
        assert not set('\\/:*?"<>|') & set(folder.name)


@pytest.mark.parametrize("markdown", MARKDOWN_FILES, ids=lambda path: str(path.relative_to(ROOT)))
def test_relative_links_resolve(markdown):
    text = markdown.read_text(encoding="utf-8")
    broken = []
    for target in LINK_PATTERN.findall(text):
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        path = unquote(target.split("#")[0])
        if path and not (markdown.parent / path).exists():
            broken.append(target)
    assert broken == []


@pytest.mark.parametrize(("task_id", "name", "canonical"), COPIES)
def test_hand_in_copies_equal_the_canonical_files(task_id, name, canonical):
    copy = all_task_folders()[task_id] / name
    assert copy.is_file()
    assert digest(copy) == digest(canonical)


FORBIDDEN_TEXT = re.compile(
    r"субагент|нейросет|искусственн|\bAI\b|Claude|"
    r"демо-данн|демонстрационн\w+ (?:данн|файл)|data/demo|seed_demo|"
    r"demo_(?:partners|products|sales)|"
    r"placeholder(?!text)|заглушк|ожида[её]т|\bTODO\b",
    re.IGNORECASE,
)


@pytest.mark.parametrize("markdown", DOCUMENTS, ids=lambda path: str(path.relative_to(ROOT)))
def test_public_texts_do_not_mention_the_build_process(markdown):
    found = FORBIDDEN_TEXT.search(markdown.read_text(encoding="utf-8"))
    assert found is None, f"{markdown.name}: «{found.group(0)}»"


@pytest.mark.parametrize("readme", README_FILES, ids=lambda path: str(path.parent.name))
def test_embedded_outputs_equal_the_result_files(readme):
    text = readme.read_text(encoding="utf-8")
    assert render_text(text, readme.parent) == text


def test_every_task_readme_names_what_was_done_and_how_to_check():
    for task_id, folder in all_task_folders().items():
        text = (folder / "README.md").read_text(encoding="utf-8")
        for heading in ("## Задание", "## Что сделано", "## Где в репозитории", "## Как проверить"):
            assert heading in text, f"в README задания {task_id} нет раздела «{heading}»"


@pytest.mark.parametrize(
    ("task_id", "paths"),
    [
        (59885, [SOURCE_SETS["59885"].partners, SOURCE_SETS["59885"].sales]),
        (
            68810,
            [
                SOURCE_SETS["68810"].partners,
                SOURCE_SETS["68810"].products,
                SOURCE_SETS["68810"].sales,
            ],
        ),
        (
            68800,
            [
                ROOT
                / "Учебная практика"
                / "учебная практика_14.09.2026"
                / "Разработка интерфейса (UI) по руководству по стилю"
                / "Screenshot_2.png"
            ],
        ),
    ],
)
def test_readme_states_the_sha256_of_every_source_file(task_id, paths):
    text = (all_task_folders()[task_id] / "README.md").read_text(encoding="utf-8")
    for path in paths:
        assert digest(path) in text, f"в README задания {task_id} нет sha256 файла {path.name}"
        assert path.name in text
