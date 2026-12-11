"""Прогоняет все проверки репозитория и записывает их настоящий вывод в папки заданий.

Что делает (по порядку):
  1. поднимает кластер, загружает файлы заданий 68810 и 59885 (scripts/dev_db.sh reset),
     запускает проверочные запросы COUNT(*) и проверку очистки;
  2. проверяет schema.sql на чистой базе (\\dt, \\d таблиц);
  3. запускает консольные запуски, наборы тестов с покрытием, ruff, аудит SQL;
  4. запускает сценарий scripts/screenshots.py (снимки окон, журнал app.log);
  5. выполняет db/queries.sql, строит ER-диаграмму, раскладывает копии файлов по папкам;
  6. подставляет записанный вывод в README папок заданий (scripts/task_folders.py);
  7. запускает полный набор тестов с покрытием и записывает его вывод, подставляет в README.

Каждый файл «результат-*.txt» начинается со строки «$ команда» и содержит настоящий вывод
команды без правок. Запуск (кластер на свободном порту, переменные окружения заданы заранее):

    export PARTNERS_DB_PORT=55433 PARTNERS_DSN=postgresql://partners@127.0.0.1:55433/partners
    QT_QPA_PLATFORM=offscreen uv run python scripts/build_proofs.py [--collect | --finish]
"""

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.task_folders import all_task_folders, render_all  # noqa: E402

DOCS = ROOT / "docs"
PROOFS_DIR = DOCS / "proofs"
DEV_DB = "scripts/dev_db.sh"
KEEP_IN_FOLDER = {"README.md", "Screenshot_2.png"}
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


@dataclass
class Proof:
    """Одна проверка: файл результата, показываемая команда, настоящая команда и задания."""

    filename: str
    shown: str
    command: list[str]
    tasks: tuple[int, ...]
    env: dict | None = None
    docs_name: str | None = None


def run(command: list[str], env: dict | None = None, check: bool = True) -> str:
    """Выполнить команду в корне репозитория; вернуть вывод (stdout и stderr вместе)."""
    result = subprocess.run(
        command,
        cwd=ROOT,
        env={**os.environ, **(env or {})},
        capture_output=True,
        text=True,
        check=False,
    )
    output = ANSI.sub("", result.stdout + result.stderr).rstrip("\n")
    if check and result.returncode != 0:
        raise SystemExit(
            f"Команда {' '.join(command)} завершилась кодом {result.returncode}:\n{output}"
        )
    return output


def save(proof: Proof, output: str) -> None:
    """Записать «$ команда» и вывод в docs/proofs и в папки заданий."""
    text = f"$ {proof.shown}\n{output}\n"
    PROOFS_DIR.mkdir(parents=True, exist_ok=True)
    (PROOFS_DIR / (proof.docs_name or proof.filename)).write_text(text, encoding="utf-8")
    folders = all_task_folders()
    for task_id in proof.tasks:
        (folders[task_id] / proof.filename).write_text(text, encoding="utf-8")
    print(f"  записано: {proof.filename} -> {len(proof.tasks)} задан.", flush=True)


def execute(proof: Proof) -> str:
    output = run(proof.command, proof.env)
    save(proof, output)
    return output


def sql_proof(
    filename: str,
    sql_file: str,
    database: str,
    tasks: tuple[int, ...],
    docs_name: str | None = None,
) -> Proof:
    shown = f"psql -d {database} -f {sql_file}"
    command = [DEV_DB, "sql", "-f", sql_file]
    return Proof(filename, shown, command, tasks, {"PARTNERS_DB_NAME": database}, docs_name)


def clean_task_folders() -> None:
    """Удалить старые снимки и файлы результатов: после прогона в папках только свежее."""
    for picture in (DOCS / "screenshots").glob("*.png"):
        picture.unlink()
    for folder in all_task_folders().values():
        for path in folder.iterdir():
            if path.name in KEEP_IN_FOLDER or not path.is_file():
                continue
            if path.suffix == ".png" or path.name.startswith(("результат-", "фрагмент-")):
                path.unlink()


def schema_proofs() -> None:
    """Применить schema.sql на чистой базе и показать, какие таблицы и столбцы создались."""
    database = "schema_check"
    env = {"PARTNERS_DB_NAME": database}
    admin = {"PARTNERS_DB_NAME": "postgres"}
    run([DEV_DB, "start"])
    run([DEV_DB, "sql", "-c", f"DROP DATABASE IF EXISTS {database}"], admin)
    run([DEV_DB, "sql", "-c", f"CREATE DATABASE {database}"], admin)
    applied = run([DEV_DB, "sql", "-f", "db/schema.sql"], env)
    tables = run([DEV_DB, "sql", "-c", "\\dt"], env)
    details = {
        name: run([DEV_DB, "sql", "-c", f"\\d {name}"], env)
        for name in ("partners", "products", "sales_history")
    }
    run([DEV_DB, "sql", "-c", f"DROP DATABASE {database}"], admin)
    head = (
        f"$ psql -d {database} -f db/schema.sql\n{applied}\n\n"
        f"$ psql -d {database} -c '\\dt'\n{tables}\n"
    )
    full = head + "".join(
        f"\n$ psql -d {database} -c '\\d {name}'\n{text}\n" for name, text in details.items()
    )
    folders = all_task_folders()
    for task_id, text in ((59884, full), (68810, head)):
        (folders[task_id] / "результат-schema.txt").write_text(text, encoding="utf-8")
    (PROOFS_DIR / "результат-schema.txt").write_text(full, encoding="utf-8")
    print("  записано: результат-schema.txt -> 2 задан.", flush=True)


def import_proofs() -> None:
    """Загрузка файлов обоих наборов и проверочные запросы к каждой из баз."""
    sets = (("68810", "partners", (68810,)), ("59885", "partners_59885", (59885,)))
    for source_set, database, tasks in sets:
        reset = [DEV_DB, "reset"] if source_set == "68810" else [DEV_DB, "reset", source_set]
        shown = " ".join(reset)
        output = run(reset)
        output = "\n".join(line for line in output.splitlines() if not line.startswith("NOTICE:"))
        save(
            Proof(
                "результат-импорта.txt",
                shown,
                reset,
                tasks,
                None,
                f"результат-импорта-{source_set}.txt",
            ),
            output,
        )
        for name, sql_file in (
            ("результат-проверки-count", "db/verify_counts.sql"),
            ("результат-проверки-очистки", "db/verify_cleaning.sql"),
        ):
            docs_name = f"{name}-{source_set}.txt"
            execute(sql_proof(f"{name}.txt", sql_file, database, tasks, docs_name))


def console_proofs() -> None:
    commands = (
        ("discount", "результат-консоли-скидка.txt", (68798, 68811)),
        ("partner", "результат-консоли-партнёр.txt", (68799, 68801)),
        ("materials", "результат-консоли-материалы.txt", (68807, 68811)),
        ("history", "результат-консоли-история.txt", (68806,)),
    )
    for name, filename, tasks in commands:
        shown = f"uv run python scripts/console_run.py {name}"
        execute(
            Proof(filename, shown, ["uv", "run", "python", "scripts/console_run.py", name], tasks)
        )


def test_proofs() -> None:
    coverage = "--cov-branch --cov-report=term-missing"
    suites = (
        (
            "результат-тестов-скидка.txt",
            "tests/test_discount.py -v --cov=app.discount " + coverage,
            (68798, 68811),
        ),
        (
            "результат-тестов-материалы.txt",
            "tests/test_materials.py -v --cov=app.materials " + coverage,
            (68807, 68809, 68811, 68813),
        ),
        ("результат-тестов-репозитория.txt", "tests/test_repository.py -v", (68799,)),
        ("результат-тестов-окон.txt", "tests/test_ui.py -v", (68802, 68804, 68805, 68808, 68812)),
        ("результат-теста-оформления.txt", "tests/test_style_guide.py -v", (68800, 68806)),
        ("результат-тестов-безопасность.txt", "tests/test_security.py -q", (68809, 68813)),
        ("результат-стресс-теста.txt", "tests/test_stress.py -v -s", (68801, 68813)),
    )
    for filename, arguments, tasks in suites:
        shown = f"uv run pytest {arguments}"
        command = ["uv", "run", "pytest", *arguments.split(), "-p", "no:cacheprovider"]
        execute(Proof(filename, shown, command, tasks))


def style_proofs() -> None:
    check = run(["uv", "run", "ruff", "check", "."])
    formatted = run(["uv", "run", "ruff", "format", "--check", "."])
    output = f"{check}\n\n$ uv run ruff format --check .\n{formatted}"
    save(
        Proof("результат-ruff.txt", "uv run ruff check .", [], (68798, 68801, 68808, 68811)), output
    )
    execute(
        Proof(
            "результат-аудита-sql.txt",
            "uv run python scripts/audit_sql.py",
            ["uv", "run", "python", "scripts/audit_sql.py"],
            (68809, 68813),
        )
    )


def scenario_proofs() -> None:
    """Сценарий со снимками: свежий app.log, снимки пишет сам сценарий."""
    log_file = ROOT / "app.log"
    log_file.unlink(missing_ok=True)
    shown = "uv run python scripts/screenshots.py"
    output = run(["uv", "run", "python", "scripts/screenshots.py"])
    save(Proof("результат-сценария.txt", shown, [], (68801, 68804, 68812, 68813)), output)
    lines = [
        line
        for line in log_file.read_text(encoding="utf-8").splitlines()
        if " WARNING " in line or " ERROR " in line
    ]
    excerpt = "\n".join(lines[:14])
    save(Proof("фрагмент-app.log.txt", "cat app.log  (фрагмент)", [], (68805, 68809)), excerpt)


def rules_proof() -> None:
    shown = "uv run python scripts/etl_rules_check.py"
    command = ["uv", "run", "python", "scripts/etl_rules_check.py"]
    execute(Proof("результат-правил-очистки.txt", shown, command, (59885, 68810)))


def queries_proof() -> None:
    execute(sql_proof("результат-queries.txt", "db/queries.sql", "partners", (59886,)))


def hand_in_copies() -> None:
    """ER-диаграмма и копии файлов, которые задания просят сдать."""
    er_output = run(["uv", "run", "python", "scripts/build_er.py"])
    save(Proof("результат-er.txt", "uv run python scripts/build_er.py", [], (59883,)), er_output)
    folders = all_task_folders()
    copies = (
        (DOCS / "er.pdf", 59883, "er.pdf"),
        (DOCS / "er.png", 59883, "er.png"),
        (ROOT / "db" / "schema.sql", 59884, "schema.sql"),
        (ROOT / "db" / "schema.sql", 68810, "schema.sql"),
        (ROOT / "db" / "queries.sql", 59886, "queries.sql"),
        (DOCS / "sql-injection-audit.md", 68809, "аудит-sql-инъекций.md"),
        (DOCS / "sql-injection-audit.md", 68813, "аудит-sql-инъекций.md"),
    )
    for source, task_id, name in copies:
        shutil.copyfile(source, folders[task_id] / name)
    print("  скопированы: er.pdf, er.png, schema.sql, queries.sql, аудит", flush=True)


def full_suite_proof(check: bool = True) -> None:
    shown = "uv run pytest --cov=app --cov-report=term-missing"
    command = [
        "uv",
        "run",
        "pytest",
        "--cov=app",
        "--cov-report=term-missing",
        "-p",
        "no:cacheprovider",
    ]
    proof = Proof("результат-всех-тестов.txt", shown, command, (68801, 68813))
    save(proof, run(command, check=check))


def collect_proofs() -> None:
    print("1. Загрузка файлов заданий и проверки базы", flush=True)
    run([DEV_DB, "start"])
    clean_task_folders()
    import_proofs()
    schema_proofs()
    print("2. Консольные запуски, тесты, ruff, аудит", flush=True)
    console_proofs()
    rules_proof()
    test_proofs()
    style_proofs()
    print("3. Сценарий со снимками окон", flush=True)
    scenario_proofs()
    print("4. Запросы queries.sql, ER-диаграмма, копии файлов", flush=True)
    run([DEV_DB, "reset"])
    queries_proof()
    hand_in_copies()
    run([DEV_DB, "reset"])


def finish_proofs() -> None:
    """Вывод полного набора тестов попадает в README, а README проверяет сам набор тестов.

    Поэтому первый прогон служит только для создания файла (его результат не проверяется),
    затем README подставляют вывод, и второй прогон должен пройти полностью.
    """
    print("5. Подстановка вывода в README, полный набор тестов", flush=True)
    full_suite_proof(check=False)
    render_all()
    full_suite_proof()
    render_all()


def main() -> int:
    """Без ключей — всё; --collect — только шаги 1-4; --finish — только шаг 5."""
    only_collect = "--collect" in sys.argv
    only_finish = "--finish" in sys.argv
    if not only_finish:
        collect_proofs()
    if not only_collect:
        finish_proofs()
    print("Готово.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
