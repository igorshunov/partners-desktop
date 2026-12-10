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
os.environ.setdefault("QT_LOGGING_RULES", "qt.qpa.*=false;default.warning=false")

import psycopg  # noqa: E402
from psycopg.rows import dict_row  # noqa: E402
from PySide6.QtCore import QByteArray, QMarginsF, QRectF, QSizeF  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QColor,
    QGuiApplication,
    QImage,
    QPageSize,
    QPainter,
    QPdfWriter,
)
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
    "white": "#FFFFFF",
    "stripe": "#F2F5FA",
    "text": "#1F2937",
    "muted": "#6B7280",
    "pk": "#B45309",
    "fk": "#2563EB",
    "uq": "#15803D",
    "line": "#374151",
}


def svg_text(x, y, content, size=13, color="text", weight="normal", anchor="start"):
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
        f'text-anchor="{anchor}" fill="{PALETTE[color]}" font-family="{FONT}">'
        f"{escape(str(content))}</text>"
    )


def svg_line(x1, y1, x2, y2, color="line"):
    return (
        f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" '
        f'stroke="{PALETTE[color]}" stroke-width="1.6"/>'
    )


def svg_path(points, color="line"):
    path = " L ".join(f"{x} {y}" for x, y in points)
    return f'<path d="M {path}" stroke="{PALETTE[color]}" stroke-width="1.6" fill="none"/>'


def load_schema(dsn: str) -> tuple[dict, list[dict]]:
    """Прочитать из каталога таблицы со столбцами и список ограничений."""
    with psycopg.connect(dsn, row_factory=dict_row) as connection:
        column_rows = connection.execute(COLUMNS_SQL).fetchall()
        constraint_rows = connection.execute(CONSTRAINTS_SQL).fetchall()
    tables: dict[str, dict] = {}
    for row in column_rows:
        table = tables.setdefault(row["table_name"], {"columns": [], "pk": set(), "uq": set()})
        column = {
            "name": row["column_name"],
            "type": short_type(row["data_type"]),
            "not_null": row["not_null"],
        }
        table["columns"].append(column)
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
    return value if value.startswith(("VARCHAR", "DECIMAL")) else value.upper()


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
        row_centers = {
            column["name"]: y + HEADER_HEIGHT + ROW_HEIGHT * index + ROW_HEIGHT / 2
            for index, column in enumerate(table["columns"])
        }
        height = HEADER_HEIGHT + ROW_HEIGHT * len(table["columns"]) + 8
        geometry[name] = {"x": x, "y": y, "height": height, "rows": row_centers}
    return geometry


def crow_foot(x, y, direction):
    """Знак «много» на горизонтальном конце связи; direction=+1 — линия уходит вправо от x."""
    tip = x + direction * FOOT_LENGTH
    return "".join(svg_line(tip, y, x, y + offset) for offset in (-8, 0, 8))


def one_bars(x, y, direction):
    """Знак «один» (двойная черта) на горизонтальном конце связи."""
    return "".join(svg_line(x + direction * d, y - 8, x + direction * d, y + 8) for d in (8, 14))


def vertical_marks(x, child_edge, child_dir, parent_edge):
    """Знаки на вертикальной связи: «много» у дочерней таблицы, «один» у родительской."""
    tip = child_edge + child_dir * FOOT_LENGTH
    foot = "".join(svg_line(x, tip, x + offset, child_edge) for offset in (-8, 0, 8))
    bars = "".join(
        svg_line(x - 8, parent_edge - child_dir * d, x + 8, parent_edge - child_dir * d)
        for d in (8, 14)
    )
    return foot + bars


def relationship_svg(fk, geometry):
    """Ломаная линия связи «один ко многим» между родительской и дочерней таблицей."""
    parent, child = geometry[fk["parent"]], geometry[fk["child"]]
    column_name = fk["child_column"]
    if abs(parent["x"] - child["x"]) < 1:
        line_x = child["x"] + BOX_WIDTH - 60
        child_above = child["y"] < parent["y"]
        child_edge = child["y"] + child["height"] if child_above else child["y"]
        parent_edge = parent["y"] if child_above else parent["y"] + parent["height"]
        return (
            svg_path([(line_x, child_edge), (line_x, parent_edge)])
            + vertical_marks(line_x, child_edge, 1 if child_above else -1, parent_edge)
            + svg_text(line_x + 8, (child_edge + parent_edge) / 2, column_name, 11, "muted")
        )
    parent_y = parent["rows"][fk["parent_column"]]
    child_y = child["rows"][fk["child_column"]]
    if parent["x"] < child["x"]:
        start_x, end_x, start_dir, end_dir = parent["x"] + BOX_WIDTH, child["x"], 1, -1
    else:
        start_x, end_x, start_dir, end_dir = parent["x"], child["x"] + BOX_WIDTH, -1, 1
    middle_x = (start_x + end_x) / 2
    path = svg_path(
        [(start_x, parent_y), (middle_x, parent_y), (middle_x, child_y), (end_x, child_y)]
    )
    marks = one_bars(start_x, parent_y, start_dir) + crow_foot(end_x, child_y, end_dir)
    label_y = min(parent_y, child_y) - 6
    label = svg_text(middle_x, label_y, column_name, 11, "muted", anchor="middle")
    return path + marks + label


def table_svg(name, table, box, foreign_columns):
    x, y = box["x"], box["y"]
    right = x + BOX_WIDTH
    parts = [
        f'<rect x="{x}" y="{y}" width="{BOX_WIDTH}" height="{box["height"]}" rx="6" '
        f'fill="{PALETTE["white"]}" stroke="{PALETTE["header"]}" stroke-width="1.6"/>',
        f'<path d="M {x} {y + HEADER_HEIGHT} L {x} {y + 6} Q {x} {y} {x + 6} {y} '
        f"L {right - 6} {y} Q {right} {y} {right} {y + 6} L {right} {y + HEADER_HEIGHT} Z"
        f'" fill="{PALETTE["header"]}"/>',
        svg_text(x + BOX_WIDTH / 2, y + 23, name, 15, "white", "bold", "middle"),
    ]
    for index, column in enumerate(table["columns"]):
        row_y = y + HEADER_HEIGHT + ROW_HEIGHT * index
        baseline = row_y + ROW_HEIGHT / 2 + 4
        if index % 2 == 1:
            parts.append(
                f'<rect x="{x + 1}" y="{row_y}" width="{BOX_WIDTH - 2}" height="{ROW_HEIGHT}" '
                f'fill="{PALETTE["stripe"]}"/>'
            )
        column_name = column["name"]
        if column_name in table["pk"]:
            parts.append(svg_text(x + 10, baseline, "PK", 11, "pk", "bold"))
        elif column_name in foreign_columns:
            parts.append(svg_text(x + 10, baseline, "FK", 11, "fk", "bold"))
        elif column_name in table["uq"]:
            parts.append(svg_text(x + 10, baseline, "UQ", 11, "uq", "bold"))
        mark = "●" if column["not_null"] else "○"
        parts.append(svg_text(x + 46, baseline, mark, 12, "muted"))
        parts.append(svg_text(x + 62, baseline, column_name))
        parts.append(svg_text(right - 10, baseline, column["type"], 12, "muted", anchor="end"))
    return "".join(parts)


def legend_svg(x, y):
    items = [
        ("PK", "pk", "первичный ключ"),
        ("FK", "fk", "внешний ключ (ON DELETE RESTRICT)"),
        ("UQ", "uq", "уникальное значение (UNIQUE)"),
        ("●", "muted", "NOT NULL (значение обязательно)"),
        ("○", "muted", "значение может быть пустым"),
    ]
    height = 46 + 22 * len(items) + 38
    parts = [
        f'<rect x="{x}" y="{y}" width="{BOX_WIDTH}" height="{height}" rx="6" fill="#FFFFFF" '
        f'stroke="{PALETTE["muted"]}" stroke-dasharray="5 4"/>',
        svg_text(x + 12, y + 22, "Обозначения", 13, weight="bold"),
    ]
    for index, (mark, color, text) in enumerate(items):
        row = y + 46 + 22 * index
        parts.append(svg_text(x + 12, row, mark, 12, color, "bold"))
        parts.append(svg_text(x + 44, row, text, 12))
    base = y + 46 + 22 * len(items) + 6
    parts.append(one_bars(x + 24, base, 1))
    parts.append(svg_line(x + 24, base, x + 120, base))
    parts.append(crow_foot(x + 120, base, -1))
    parts.append(svg_text(x + 134, base + 4, "связь «один ко многим»", 12))
    return "".join(parts)


def build_svg(tables, foreign_keys):
    geometry = box_geometry(tables)
    foreign_by_table: dict[str, set[str]] = {}
    for fk in foreign_keys:
        foreign_by_table.setdefault(fk["child"], set()).add(fk["child_column"])
    width = MARGIN * 2 + 3 * BOX_WIDTH + 2 * COLUMN_GAP
    height = max(box["y"] + box["height"] for box in geometry.values()) + MARGIN
    subtitle = (
        "Логическая модель PostgreSQL: таблицы, ключи, ограничения. Построена по db/schema.sql."
    )
    body = [
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#FFFFFF"/>',
        svg_text(MARGIN, 48, "ER-диаграмма базы данных CRM «Партнёры» (3NF)", 22, weight="bold"),
        svg_text(MARGIN, 72, subtitle, 13, "muted"),
    ]
    body.extend(relationship_svg(fk, geometry) for fk in foreign_keys)
    for name, table in tables.items():
        body.append(table_svg(name, table, geometry[name], foreign_by_table.get(name, set())))
    material = geometry.get("material_types")
    if material:
        note = "Ссылок на справочник нет: его значения читает расчёт материалов."
        note_y = material["y"] + material["height"] + 20
        body.append(svg_text(material["x"], note_y, note, 11, "muted"))
    partner_types = geometry["partner_types"]
    body.append(legend_svg(MARGIN, partner_types["y"] + partner_types["height"] + 30))
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">' + "".join(body) + "</svg>"
    )
    return svg, width, height


def write_outputs(svg, width, height):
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
