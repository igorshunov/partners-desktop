"""Статический аудит SQL: находит все вызовы execute()/executemany()/copy() в пакете app.

Правило безопасности: текст запроса — всегда готовая константа (строковый литерал на уровне
модуля), а значения передаются отдельным аргументом-параметром. Запрос, собранный из
f-строки, конкатенации, % или .format(), аудит помечает как небезопасный.

Запуск:  uv run python scripts/audit_sql.py              печатает таблицу в формате Markdown
         uv run python scripts/audit_sql.py --write-doc  пересобирает docs/sql-injection-audit.md
         uv run python scripts/audit_sql.py --check-doc  проверяет, что документ соответствует коду
Код возврата 1, если найден небезопасный вызов (или документ устарел при --check-doc).
"""

import ast
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIR = ROOT / "app"
SQL_METHODS = {"execute", "executemany", "copy"}
DOCUMENT = ROOT / "docs" / "sql-injection-audit.md"


@dataclass
class QueryCall:
    path: str
    line: int
    method: str
    constant: str
    sql: str
    parameters: str
    safe: bool
    reason: str


def module_constants(tree: ast.Module) -> dict[str, object]:
    """Константы уровня модуля, значение которых — литерал (строка, кортеж, словарь строк)."""
    constants = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id.isupper():
                try:
                    constants[target.id] = ast.literal_eval(node.value)
                except ValueError:
                    constants[target.id] = None
    return constants


def loop_variables(tree: ast.Module) -> dict[str, str]:
    """Переменные цикла for x in КОНСТАНТА: имя переменной -> имя константы."""
    result = {}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.For)
            and isinstance(node.target, ast.Name)
            and isinstance(node.iter, ast.Name)
        ):
            result[node.target.id] = node.iter.id
    return result


def describe_sql(value: object) -> str:
    if isinstance(value, str):
        return " ".join(value.split())
    if isinstance(value, tuple):
        return " | ".join(describe_sql(item) for item in value)
    if isinstance(value, dict):
        return " | ".join(f"{key}: {describe_sql(item)}" for key, item in value.items())
    return "?"


def inspect_call(node: ast.Call, path: str, constants: dict, loops: dict) -> QueryCall:
    argument = node.args[0] if node.args else None
    parameters = ast.unparse(node.args[1]) if len(node.args) > 1 else "—"
    method = node.func.attr
    base = (path, node.lineno, method)
    if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
        return QueryCall(*base, "(литерал)", " ".join(argument.value.split()), parameters, True, "")
    name = None
    if isinstance(argument, ast.Name):
        name = loops.get(argument.id, argument.id)
    elif isinstance(argument, ast.Subscript) and isinstance(argument.value, ast.Name):
        name = argument.value.id
    if name is not None and constants.get(name) is not None:
        return QueryCall(*base, name, describe_sql(constants[name]), parameters, True, "")
    shown = ast.unparse(argument) if argument is not None else "(нет аргумента)"
    return QueryCall(*base, shown, "?", parameters, False, "текст запроса не является константой")


def audit(source_dir: Path = SOURCE_DIR) -> list[QueryCall]:
    calls = []
    for path in sorted(source_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        constants = module_constants(tree)
        loops = loop_variables(tree)
        relative = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else path.name
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in SQL_METHODS
                and node.args
            ):
                calls.append(inspect_call(node, relative, constants, loops))
    return sorted(calls, key=lambda call: (call.path, call.line))


def to_markdown(calls: list[QueryCall]) -> str:
    lines = [
        "| № | Файл:строка | Вызов | Константа с SQL | Параметры | Результат |",
        "|---|---|---|---|---|---|",
    ]
    for number, call in enumerate(calls, start=1):
        if not call.safe:
            verdict = f"НЕБЕЗОПАСНО: {call.reason}"
        elif call.parameters == "—":
            verdict = "текст — константа, значений нет"
        else:
            verdict = "текст — константа, значения передаются параметрами"
        lines.append(
            f"| {number} | `{call.path}:{call.line}` | `{call.method}()` | `{call.constant}` "
            f"| `{call.parameters}` | {verdict} |"
        )
    return "\n".join(lines)


def sql_listing(calls: list[QueryCall]) -> str:
    """Тексты запросов: по одному на константу."""
    seen = set()
    lines = []
    for call in calls:
        if call.constant in seen or call.constant == "(литерал)":
            continue
        seen.add(call.constant)
        lines.append(f"- `{call.constant}`: {call.sql}")
    return "\n".join(lines)


def query_texts(calls: list[QueryCall], source_dir: Path = SOURCE_DIR) -> str:
    """Полные тексты запросов (как в исходниках), по одному разделу на константу."""
    constants = {}
    for path in sorted(source_dir.rglob("*.py")):
        constants.update(module_constants(ast.parse(path.read_text(encoding="utf-8"))))
    sections = []
    seen = set()
    for call in calls:
        if call.constant in seen or call.constant not in constants:
            continue
        seen.add(call.constant)
        value = constants[call.constant]
        if isinstance(value, str):
            body = value.strip()
        elif isinstance(value, tuple):
            body = "\n\n".join(item.strip() for item in value)
        else:
            body = "\n\n".join(f"-- {key}\n{item.strip()}" for key, item in value.items())
        sections.append(f"#### `{call.constant}`\n\n```sql\n{body}\n```\n")
    return "\n".join(sections)


def replace_between(text: str, name: str, new: str) -> str:
    """Заменить содержимое между маркерами <!-- name:start --> и <!-- name:end -->."""
    pattern = re.compile(rf"(<!-- {name}:start -->\n).*?(<!-- {name}:end -->)", re.DOTALL)
    return pattern.sub(lambda match: f"{match.group(1)}{new}\n{match.group(2)}", text, count=1)


def render_document(text: str, calls: list[QueryCall]) -> str:
    """Подставить в документ таблицу вызовов, их число и тексты запросов из кода."""
    text = re.sub(r"<!--n-->\d+<!--/n-->", f"<!--n-->{len(calls)}<!--/n-->", text)
    text = replace_between(text, "calls", to_markdown(calls))
    return replace_between(text, "texts", query_texts(calls).rstrip("\n"))


def main() -> int:
    calls = audit()
    if "--write-doc" in sys.argv or "--check-doc" in sys.argv:
        current = DOCUMENT.read_text(encoding="utf-8")
        updated = render_document(current, calls)
        if "--check-doc" in sys.argv:
            return 0 if updated == current and not [c for c in calls if not c.safe] else 1
        DOCUMENT.write_text(updated, encoding="utf-8")
        print(f"Документ {DOCUMENT.name} пересобран: вызовов {len(calls)}")
        return 0
    print(to_markdown(calls))
    if "--sql" in sys.argv:
        print()
        print(sql_listing(calls))
    unsafe = [call for call in calls if not call.safe]
    print(f"\nВсего вызовов: {len(calls)}, небезопасных: {len(unsafe)}")
    return 1 if unsafe else 0


if __name__ == "__main__":
    sys.exit(main())
