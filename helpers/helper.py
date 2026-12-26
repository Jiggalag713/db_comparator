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


INVENTORY_TEMPLATE = Environment(autoescape=True).from_string(
    "<!DOCTYPE html>\n"
    "<html>\n"
    "<head>\n"
    '<meta charset="utf-8">\n'
    "<title>Table inventory</title>\n"
    "<style>\n"
    "table { border-collapse: collapse; }\n"
    "th, td { border: 1px solid #999; padding: 4px 8px; }\n"
    "th { background: #eee; text-align: left; }\n"
    ".missing { color: #b00; }\n"
    "</style>\n"
    "</head>\n"
    "<body>\n"
    "<h1>Table inventory</h1>\n"
    "{% if missing_in_prod %}"
    '<h2 class="missing">Missing in prod (present only in test)</h2>\n'
    "<ul>\n"
    "{% for table in missing_in_prod %}<li>{{ table }}</li>\n{% endfor %}"
    "</ul>\n"
    "{% endif %}"
    "{% if missing_in_test %}"
    '<h2 class="missing">Missing in test (present only in prod)</h2>\n'
    "<ul>\n"
    "{% for table in missing_in_test %}<li>{{ table }}</li>\n{% endfor %}"
    "</ul>\n"
    "{% endif %}"
    "{% if skipped_with_reason %}"
    "<h2>Skipped from comparing (different structure)</h2>\n"
    "<table>\n"
    "<tr><th>Table</th><th>Reason</th></tr>\n"
    "{% for table, reason in skipped_with_reason.items() %}"
    "<tr><td>{{ table }}</td><td>{{ reason }}</td></tr>\n"
    "{% endfor %}"
    "</table>\n"
    "{% endif %}"
    "{% if structure_drift %}"
    "<h2>Included with different structure (compared anyway)</h2>\n"
    "<table>\n"
    "<tr><th>Table</th><th>Reason</th></tr>\n"
    "{% for table, reason in structure_drift.items() %}"
    "<tr><td>{{ table }}</td><td>{{ reason }}</td></tr>\n"
    "{% endfor %}"
    "</table>\n"
    "{% endif %}"
    "{% if not (missing_in_prod or missing_in_test or skipped_with_reason or structure_drift) %}"
    "<p>All compared tables are present in both databases and have matching structures.</p>\n"
    "{% endif %}"
    "</body>\n"
    "</html>\n"
)


def write_inventory_report(inventory, result_dir, logger) -> str:
    """Writes the table inventory (composition mismatches) to inventory.html.

    Inventory keys: missing_in_prod, missing_in_test (sorted table name lists),
    skipped_with_reason ({table: reason}) for tables excluded because of
    different structures and structure_drift ({table: reason}) for explicitly
    included tables compared despite different structures. Returns the
    written report path."""
    result_file = f"{result_dir}inventory.html"
    with open(result_file, "w", encoding="utf-8") as file:
        file.write(INVENTORY_TEMPLATE.render(**inventory))
    logger.info(f"Table inventory saved to {result_file}")
    return result_file
