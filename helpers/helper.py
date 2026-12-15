"""Module intended to store some common methods"""

import re

from jinja2 import Environment

REPORT_TEMPLATE = Environment(autoescape=True).from_string(
    "<!DOCTYPE html>\n"
    "<html>\n"
    "<head>\n"
    '<meta charset="utf-8">\n'
    "<title>{{ table }}</title>\n"
    "<style>\n"
    "table { border-collapse: collapse; }\n"
    "th, td { border: 1px solid #999; padding: 4px 8px; }\n"
    "th { background: #eee; text-align: left; }\n"
    "</style>\n"
    "</head>\n"
    "<body>\n"
    "<h1>{{ table }}</h1>\n"
    "<table>\n"
    "<tr>{% for column in columns %}<th>{{ column }}</th>{% endfor %}</tr>\n"
    "{% for row in rows %}"
    "<tr>{% for value in row %}<td>{{ 'NULL' if value is none else value }}</td>{% endfor %}</tr>\n"
    "{% endfor %}"
    "</table>\n"
    "</body>\n"
    "</html>\n"
)

WINDOWS_RESERVED_STEMS = frozenset(
    ["CON", "PRN", "AUX", "NUL"]
    + [f"COM{index}" for index in range(1, 10)]
    + [f"LPT{index}" for index in range(1, 10)]
)


def safe_file_stem(table: str) -> str:
    """Maps a table name to a filesystem-safe file stem."""
    stem = re.sub(r"[^\w.\- ]", "_", table)
    if stem.split(".")[0].upper() in WINDOWS_RESERVED_STEMS:
        stem = f"_{stem}"
    return stem


def write_to_file(result, table, result_dir, logger) -> str | None:
    """Method intended to write results of comparison to file in HTML format.

    Result is a tuple (columns, rows); empty rows means no difference.
    Returns the written report path, or None when there is no difference."""
    columns, rows = result
    result_file = f"{result_dir}{safe_file_stem(table)}.html"
    if rows:
        with open(result_file, "w", encoding="utf-8") as file:
            file.write(REPORT_TEMPLATE.render(table=table, columns=columns, rows=rows))
            logger.warning(f"Comparing of tables {table} finished, tables differ...")
            logger.debug(f"Results saved to file {result_file}")
        return result_file
    return None
