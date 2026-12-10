"""Структура репозитория: 20 папок заданий, README в каждой, рабочие ссылки, копии совпадают."""

import hashlib
import re
from pathlib import Path
from urllib.parse import unquote

import pytest

from scripts.task_folders import TASKS, all_task_folders

ROOT = Path(__file__).resolve().parent.parent
LINK_PATTERN = re.compile(r"!?\[[^\]]*\]\(([^)\s]+(?:%28[^)\s]*)?)\)")
MARKDOWN_FILES = [ROOT / "README.md", ROOT / "data" / "demo" / "README.md"]
MARKDOWN_FILES += sorted(ROOT.glob("Учебная практика/*/*/README.md"))
COPIES = (
    (59883, "er.pdf", ROOT / "docs" / "er.pdf"),
    (59884, "schema.sql", ROOT / "db" / "schema.sql"),
    (68810, "schema.sql", ROOT / "db" / "schema.sql"),
    (59886, "queries.sql", ROOT / "db" / "queries.sql"),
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


def test_public_texts_do_not_mention_the_build_process():
    forbidden = re.compile(
        r"субагент|нейросет|искусственн|ожида[её]т файл|\bAI\b|Claude", re.IGNORECASE
    )
    for markdown in MARKDOWN_FILES:
        assert not forbidden.search(markdown.read_text(encoding="utf-8")), markdown
