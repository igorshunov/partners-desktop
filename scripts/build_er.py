"""Построение ER-диаграммы по каталогу PostgreSQL: docs/er.svg, docs/er.pdf, docs/er.png.

Диаграмма строится по фактической схеме базы (таблицы, столбцы, PK, FK, UNIQUE, NOT NULL),
которую создал db/schema.sql, поэтому она не расходится со скриптом. PDF формируется
средствами Qt (QSvgRenderer + QPdfWriter): дополнительных программ не требуется.

Запуск:  PARTNERS_DSN=... uv run python scripts/build_er.py
"""

import os
import re
import sys
from html import escape
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402
from PySide6.QtCore import QByteArray, QMarginsF, QRectF, QSizeF  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPageSize, QPainter, QPdfWriter  # noqa: E402
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT / "docs"
DEFAULT_DSN = "postgresql://partners@127.0.0.1:55432/partners"

COLUMNS_SQL = """
SELECT c.relname AS table_name,
       a.attname AS column_name,
       format_type(a.atttypid, a.atttypmod) AS data_type,
       a.attnotnull AS not_null
FROM pg_class AS c
JOIN pg_namespace AS n ON n.oid = c.relnamespace
JOIN pg_attribute AS a ON a.attrelid = c.oid
WHERE n.nspname = current_schema()
  AND c.relkind = 'r'
  AND a.attnum > 0
  AND NOT a.attisdropped
ORDER BY c.relname, a.attnum
"""

CONSTRAINTS_SQL = """
SELECT t.relname AS table_name,
       con.contype AS kind,
       ARRAY(SELECT a.attname
             FROM unnest(con.conkey) AS k
             JOIN pg_attribute AS a ON a.attrelid = con.conrelid AND a.attnum = k) AS columns,
       ft.relname AS ref_table,
       ARRAY(SELECT a.attname
             FROM unnest(con.confkey) AS k
             JOIN pg_attribute AS a ON a.attrelid = con.confrelid AND a.attnum = k) AS ref_columns
FROM pg_constraint AS con
JOIN pg_class AS t ON t.oid = con.conrelid
JOIN pg_namespace AS n ON n.oid = t.relnamespace
LEFT JOIN pg_class AS ft ON ft.oid = con.confrelid
WHERE n.nspname = current_schema()
  AND con.contype IN ('p', 'u', 'f')
"""

# Положение таблиц на диаграмме: (колонка, строка). Новые таблицы встанут в свободные ячейки.
GRID_POSITIONS = {
    "partner_types": (0, 0),
    "partners": (1, 0),
    "sales_history": (2, 0),
    "material_types": (0, 1),
    "product_types": (1, 1),
    "products": (2, 1),
}
BOX_WIDTH = 300
ROW_HEIGHT = 22
HEADER_HEIGHT = 34
COLUMN_GAP = 150
ROW_TOP = (110, 450)
MARGIN = 40
FOOT_LENGTH = 14
FONT = "Helvetica Neue, Arial, sans-serif"

PALETTE = {
    "header": "#2F4B7C",
    "header_text": "#FFFFFF",
    "border": "#2F4B7C",
    "fill": "#FFFFFF",
    "stripe": "#F2F5FA",
    "text": "#1F2937",
    "muted": "#6B7280",
    "pk": "#B45309",
    "fk": "#2563EB",
    "uq": "#15803D",
    "line": "#374151",
}


def load_schema(dsn: str) -> tuple[dict, list[dict]]:
    """Прочитать из каталога таблицы со столбцами и список ограничений."""
    with psycopg.connect(dsn, row_factory=dict_row) as connection:
        column_rows = connection.execute(COLUMNS_SQL).fetchall()
        constraint_rows = connection.execute(CONSTRAINTS_SQL).fetchall()
    tables: dict[str, dict] = {}
    for row in column_rows:
        table = tables.setdefault(row["table_name"], {"columns": [], "pk": set(), "uq": set()})
        table["columns"].append(
            {"name": row["column_name"], "type": short_type(row["data_type"]), "not_null": row["not_null"]}
        )
    foreign_keys = []
    for row in constraint_rows:
        table = tables[row["table_name"]]
        if row["kind"] == "p":
            table["pk"].update(row["columns"])
        elif row["kind"] == "u" and len(row["columns"]) == 1:
            table["uq"].update(row["columns"])
        elif row["kind"] == "f":
            foreign_keys.append(
                {
                    "child": row["table_name"],
                    "child_column": row["columns"][0],
                    "parent": row["ref_table"],
                    "parent_column": row["ref_columns"][0],
                }
            )
    return tables, foreign_keys


def short_type(data_type: str) -> str:
    """Имя типа PostgreSQL в привычном для SQL-скриптов виде."""
    value = data_type.replace("character varying", "VARCHAR").replace("integer", "INT")
    value = value.replace("numeric", "DECIMAL").replace("timestamp without time zone", "TIMESTAMP")
    value = re.sub(r"\s+", "", value) if "DECIMAL" in value else value
    return value.upper() if not value.startswith(("VARCHAR", "DECIMAL")) else value


def box_geometry(tables: dict) -> dict[str, dict]:
    """Координаты каждой таблицы: x, y, высота и y-центры строк столбцов."""
    free_cells = iter((c, r) for r in range(2) for c in range(3))
    used = set(GRID_POSITIONS.values())
    geometry = {}
    for name, table in tables.items():
        cell = GRID_POSITIONS.get(name)
        if cell is None:
            cell = next(candidate for candidate in free_cells if candidate not in used)
            used.add(cell)
        x = MARGIN + cell[0] * (BOX_WIDTH + COLUMN_GAP)
        y = ROW_TOP[cell[1]]
        height = HEADER_HEIGHT + ROW_HEIGHT * len(table["columns"]) + 8
        row_centers = {
            column["name"]: y + HEADER_HEIGHT + ROW_HEIGHT * index + ROW_HEIGHT / 2
            for index, column in enumerate(table["columns"])
        }
        geometry[name] = {"x": x, "y": y, "height": height, "rows": row_centers}
    return geometry


def crow_foot(x: float, y: float, direction: int) -> str:
    """Знак «много» на горизонтальном конце связи; direction=+1 — линия уходит вправо от x."""
    tip = x + direction * FOOT_LENGTH
    return "".join(
        f'<line x1="{tip}" y1="{y}" x2="{x}" y2="{y + offset}" stroke="{PALETTE["line"]}" stroke-width="1.6"/>'
        for offset in (-8, 0, 8)
    )


def one_bars(x: float, y: float, direction: int) -> str:
    """Знак «один» (двойная черта) на горизонтальном конце связи."""
    bars = []
    for distance in (8, 14):
        bx = x + direction * distance
        bars.append(
            f'<line x1="{bx}" y1="{y - 8}" x2="{bx}" y2="{y + 8}" stroke="{PALETTE["line"]}" stroke-width="1.6"/>'
        )
    return "".join(bars)


def vertical_marks(x: float, child_edge: float, child_dir: int, parent_edge: float) -> str:
    """Знаки на вертикальной связи: «много» у дочерней таблицы, «один» у родительской."""
    color = PALETTE["line"]
    foot = "".join(
        f'<line x1="{x}" y1="{child_edge + child_dir * FOOT_LENGTH}" x2="{x + offset}" '
        f'y2="{child_edge}" stroke="{color}" stroke-width="1.6"/>'
        for offset in (-8, 0, 8)
    )
    bars = "".join(
        f'<line x1="{x - 8}" y1="{parent_edge - child_dir * distance}" x2="{x + 8}" '
        f'y2="{parent_edge - child_dir * distance}" stroke="{color}" stroke-width="1.6"/>'
        for distance in (8, 14)
    )
    return foot + bars


def relationship_svg(fk: dict, geometry: dict) -> str:
    """Ломаная линия связи «один ко многим» между родительской и дочерней таблицей."""
    parent, child = geometry[fk["parent"]], geometry[fk["child"]]
    stroke = f'stroke="{PALETTE["line"]}" stroke-width="1.6" fill="none"'
    label_style = f'font-size="11" fill="{PALETTE["muted"]}" font-family="{FONT}"'
    if abs(parent["x"] - child["x"]) < 1:
        line_x = child["x"] + BOX_WIDTH - 60
        child_above = child["y"] < parent["y"]
        child_edge = child["y"] + child["height"] if child_above else child["y"]
        parent_edge = parent["y"] if child_above else parent["y"] + parent["height"]
        child_dir = 1 if child_above else -1
        label_y = (child_edge + parent_edge) / 2
        return (
            f'<path d="M {line_x} {child_edge} L {line_x} {parent_edge}" {stroke}/>'
            + vertical_marks(line_x, child_edge, child_dir, parent_edge)
            + f'<text x="{line_x + 8}" y="{label_y}" {label_style}>{escape(fk["child_column"])}</text>'
        )
    parent_y = parent["rows"][fk["parent_column"]]
    child_y = child["rows"][fk["child_column"]]
    if parent["x"] < child["x"]:
        start_x, end_x = parent["x"] + BOX_WIDTH, child["x"]
        start_dir, end_dir = 1, -1
    else:
        start_x, end_x = parent["x"], child["x"] + BOX_WIDTH
        start_dir, end_dir = -1, 1
    middle_x = (start_x + end_x) / 2
    path = (
        f'<path d="M {start_x} {parent_y} L {middle_x} {parent_y} '
        f'L {middle_x} {child_y} L {end_x} {child_y}" {stroke}/>'
    )
    marks = one_bars(start_x, parent_y, start_dir) + crow_foot(end_x, child_y, end_dir)
    label = (
        f'<text x="{middle_x}" y="{min(parent_y, child_y) - 6}" text-anchor="middle" '
        f'{label_style}>{escape(fk["child_column"])}</text>'
    )
    return path + marks + label


def table_svg(name: str, table: dict, box: dict, foreign_columns: set[str]) -> str:
    x, y, height = box["x"], box["y"], box["height"]
    parts = [
        f'<rect x="{x}" y="{y}" width="{BOX_WIDTH}" height="{height}" rx="6" '
        f'fill="{PALETTE["fill"]}" stroke="{PALETTE["border"]}" stroke-width="1.6"/>',
        f'<path d="M {x} {y + HEADER_HEIGHT} L {x} {y + 6} Q {x} {y} {x + 6} {y} '
        f'L {x + BOX_WIDTH - 6} {y} Q {x + BOX_WIDTH} {y} {x + BOX_WIDTH} {y + 6} '
        f'L {x + BOX_WIDTH} {y + HEADER_HEIGHT} Z" fill="{PALETTE["header"]}"/>',
        f'<text x="{x + BOX_WIDTH / 2}" y="{y + 23}" font-size="15" font-weight="bold" '
        f'text-anchor="middle" fill="{PALETTE["header_text"]}" font-family="{FONT}">{escape(name)}</text>',
    ]
    for index, column in enumerate(table["columns"]):
        row_y = y + HEADER_HEIGHT + ROW_HEIGHT * index
        center = row_y + ROW_HEIGHT / 2 + 4
        if index % 2 == 1:
            parts.append(
                f'<rect x="{x + 1}" y="{row_y}" width="{BOX_WIDTH - 2}" height="{ROW_HEIGHT}" fill="{PALETTE["stripe"]}"/>'
            )
        marker, color = "", PALETTE["text"]
        if column["name"] in table["pk"]:
            marker, color = "PK", PALETTE["pk"]
        elif column["name"] in foreign_columns:
            marker, color = "FK", PALETTE["fk"]
        elif column["name"] in table["uq"]:
            marker, color = "UQ", PALETTE["uq"]
        if marker:
            parts.append(
                f'<text x="{x + 10}" y="{center}" font-size="11" font-weight="bold" fill="{color}" font-family="{FONT}">{marker}</text>'
            )
        if column["name"] in table["uq"] and marker != "UQ":
            parts.append(
                f'<text x="{x + 34}" y="{center}" font-size="9" fill="{PALETTE["uq"]}" font-family="{FONT}">UQ</text>'
            )
        dot = "●" if column["not_null"] else "○"
        parts.append(
            f'<text x="{x + 46}" y="{center}" font-size="12" fill="{PALETTE["muted"]}" font-family="{FONT}">{dot}</text>'
        )
        parts.append(
            f'<text x="{x + 62}" y="{center}" font-size="13" fill="{PALETTE["text"]}" font-family="{FONT}">{escape(column["name"])}</text>'
        )
        parts.append(
            f'<text x="{x + BOX_WIDTH - 10}" y="{center}" font-size="12" text-anchor="end" fill="{PALETTE["muted"]}" font-family="{FONT}">{escape(column["type"])}</text>'
        )
    return "".join(parts)


def legend_svg(x: float, y: float) -> str:
    items = [
        ("PK", PALETTE["pk"], "первичный ключ"),
        ("FK", PALETTE["fk"], "внешний ключ (ON DELETE RESTRICT)"),
        ("UQ", PALETTE["uq"], "уникальное значение (UNIQUE)"),
        ("●", PALETTE["muted"], "NOT NULL (значение обязательно)"),
        ("○", PALETTE["muted"], "значение может быть пустым"),
    ]
    parts = [
        f'<rect x="{x}" y="{y}" width="{BOX_WIDTH}" height="{46 + 22 * len(items) + 38}" rx="6" fill="#FFFFFF" stroke="{PALETTE["muted"]}" stroke-dasharray="5 4"/>',
        f'<text x="{x + 12}" y="{y + 22}" font-size="13" font-weight="bold" fill="{PALETTE["text"]}" font-family="{FONT}">Обозначения</text>',
    ]
    for index, (mark, color, text) in enumerate(items):
        row = y + 46 + 22 * index
        parts.append(
            f'<text x="{x + 12}" y="{row}" font-size="12" font-weight="bold" fill="{color}" font-family="{FONT}">{mark}</text>'
        )
        parts.append(
            f'<text x="{x + 44}" y="{row}" font-size="12" fill="{PALETTE["text"]}" font-family="{FONT}">{escape(text)}</text>'
        )
    base = y + 46 + 22 * len(items) + 6
    parts.append(one_bars(x + 24, base, 1))
    parts.append(f'<line x1="{x + 24}" y1="{base}" x2="{x + 120}" y2="{base}" stroke="{PALETTE["line"]}" stroke-width="1.6"/>')
    parts.append(crow_foot(x + 120, base, -1))
    parts.append(
        f'<text x="{x + 134}" y="{base + 4}" font-size="12" fill="{PALETTE["text"]}" font-family="{FONT}">связь «один ко многим»</text>'
    )
    return "".join(parts)


def build_svg(tables: dict, foreign_keys: list[dict]) -> tuple[str, float, float]:
    geometry = box_geometry(tables)
    foreign_by_table: dict[str, set[str]] = {}
    for fk in foreign_keys:
        foreign_by_table.setdefault(fk["child"], set()).add(fk["child_column"])
    width = MARGIN * 2 + 3 * BOX_WIDTH + 2 * COLUMN_GAP
    height = max(box["y"] + box["height"] for box in geometry.values()) + MARGIN
    body = [
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#FFFFFF"/>',
        f'<text x="{MARGIN}" y="48" font-size="22" font-weight="bold" fill="{PALETTE["text"]}" font-family="{FONT}">ER-диаграмма базы данных CRM «Партнёры» (3NF)</text>',
        f'<text x="{MARGIN}" y="72" font-size="13" fill="{PALETTE["muted"]}" font-family="{FONT}">Логическая модель PostgreSQL: таблицы, ключи, ограничения. Построена по схеме db/schema.sql.</text>',
    ]
    body.extend(relationship_svg(fk, geometry) for fk in foreign_keys)
    for name, table in tables.items():
        body.append(table_svg(name, table, geometry[name], foreign_by_table.get(name, set())))
    material = geometry.get("material_types")
    if material:
        body.append(
            f'<text x="{material["x"]}" y="{material["y"] + material["height"] + 20}" font-size="11" '
            f'fill="{PALETTE["muted"]}" font-family="{FONT}">Ссылок на справочник нет: его значения '
            f'читает расчёт материалов.</text>'
        )
    legend_y = geometry["partner_types"]["y"] + geometry["partner_types"]["height"] + 30
    body.append(legend_svg(MARGIN, legend_y))
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">' + "".join(body) + "</svg>"
    )
    return svg, width, height


def write_outputs(svg: str, width: float, height: float) -> None:
    DOCS_DIR.mkdir(exist_ok=True)
    (DOCS_DIR / "er.svg").write_text(svg, encoding="utf-8")
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    if not renderer.isValid():
        raise SystemExit("SVG диаграммы не разобран")
    writer = QPdfWriter(str(DOCS_DIR / "er.pdf"))
    writer.setResolution(72)
    writer.setPageSize(QPageSize(QSizeF(width, height), QPageSize.Unit.Point))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    writer.setTitle("ER-диаграмма базы данных CRM «Партнёры»")
    painter = QPainter(writer)
    renderer.render(painter, QRectF(0, 0, width, height))
    painter.end()
    scale = 2
    image = QImage(int(width * scale), int(height * scale), QImage.Format.Format_ARGB32)
    image.fill(QColor("#FFFFFF"))
    painter = QPainter(image)
    renderer.render(painter, QRectF(0, 0, width * scale, height * scale))
    painter.end()
    image.save(str(DOCS_DIR / "er.png"))


def main() -> int:
    application = QGuiApplication.instance() or QGuiApplication(sys.argv)
    tables, foreign_keys = load_schema(os.environ.get("PARTNERS_DSN", DEFAULT_DSN))
    svg, width, height = build_svg(tables, foreign_keys)
    write_outputs(svg, width, height)
    print(f"ER-диаграмма: таблиц {len(tables)}, связей {len(foreign_keys)} -> docs/er.pdf")
    del application
    return 0


if __name__ == "__main__":
    sys.exit(main())
