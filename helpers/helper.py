"""Module intended to store some common methods"""

import csv
import os
import re
from pathlib import Path

from jinja2 import (
    Environment,
    FileSystemLoader,
    StrictUndefined,
    Template,
    TemplateSyntaxError,
    UndefinedError,
)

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
    "{% for section in sections %}"
    "<h2>{{ section.title }}</h2>\n"
    "<table>\n"
    "<tr>{% for column in section.columns %}<th>{{ column }}</th>{% endfor %}</tr>\n"
    "{% for row in section.rows %}"
    "<tr>{% for value in row %}<td>{{ 'NULL' if value is none else value }}</td>{% endfor %}</tr>\n"
    "{% endfor %}"
    "</table>\n"
    "{% endfor %}"
    "</body>\n"
    "</html>\n"
)

WINDOWS_RESERVED_STEMS = frozenset(
    ["CON", "PRN", "AUX", "NUL"]
    + [f"COM{index}" for index in range(1, 10)]
    + [f"LPT{index}" for index in range(1, 10)]
)


def max_parallel_workers() -> int:
    """Returns the real upper bound of simultaneously comparable tables
    on this machine (issue #130)."""
    return max(1, os.cpu_count() or 1)


def safe_file_stem(table: str) -> str:
    """Maps a table name to a filesystem-safe file stem."""
    stem = re.sub(r"[^\w.\- ]", "_", table)
    if stem.split(".")[0].upper() in WINDOWS_RESERVED_STEMS:
        stem = f"_{stem}"
    return stem


def load_report_template(path, logger) -> Template:
    """Loads a custom jinja2 report template, or returns the built-in one.

    An empty or missing path means the built-in REPORT_TEMPLATE. Reading
    errors and jinja2 syntax errors raise ValueError with a message that
    names the file, so callers can abort the run before any comparison
    work starts (issue #111). A strict dry render also rejects references
    to variables the renderer never provides (a typo like {{ tablee }}
    would otherwise silently render as empty)."""
    if not path:
        return REPORT_TEMPLATE
    template_path = Path(path)
    # Template files are operator-provided configuration rather than
    # remote user input; the file loader is jinja2's intended way to
    # load them and keeps file content out of string-based compilation.
    loader = FileSystemLoader(str(template_path.parent), encoding="utf-8")
    try:
        template = Environment(autoescape=True, loader=loader).get_template(template_path.name)
    except OSError as err:
        raise ValueError(f"Report template file {path} could not be read: {err}") from err
    except UnicodeDecodeError as err:
        raise ValueError(f"Report template file {path} is not a valid UTF-8 text file") from err
    except TemplateSyntaxError as err:
        raise ValueError(
            f"Report template {path} has invalid jinja2 syntax: {err.message}"
        ) from err
    # Dry render with StrictUndefined: an unknown variable name fails here,
    # at startup, instead of producing silently empty report fragments.
    # Only runtime data lookups (out-of-range indexes and friends) stay
    # lenient during the real render.
    try:
        Environment(autoescape=True, undefined=StrictUndefined, loader=loader).get_template(
            template_path.name
        ).render(table="", columns=[], rows=[], sections=[])
    except UndefinedError as err:
        raise ValueError(
            f"Report template {path} has an undefined variable: {err.message}"
        ) from err
    logger.debug(f"Custom report template loaded from {path}")
    return template


def write_to_file(result, table, result_dir, logger, template=None) -> str | None:
    """Method intended to write results of comparison to file in HTML format.

    Result is a tuple (columns, rows); empty rows means no difference.
    A custom template (already loaded by load_report_template) is used
    when given, otherwise the built-in REPORT_TEMPLATE.
    Returns the written report path, or None when there is no difference."""
    columns, rows = result
    result_file = f"{result_dir}{safe_file_stem(table)}.html"
    active = template if template is not None else REPORT_TEMPLATE
    if rows:
        with open(result_file, "w", encoding="utf-8") as file:
            file.write(active.render(table=table, columns=columns, rows=rows, sections=[]))
            logger.warning(f"Comparing of tables {table} finished, tables differ...")
            logger.debug(f"Results saved to file {result_file}")
        return result_file
    return None


SCHEMA_SECTION_TITLES = {"indexes": "Indexes", "constraints": "Constraints", "triggers": "Triggers"}


def write_schema_report(result, table, result_dir, logger, template=None) -> str | None:
    """Writes the schema report of one table with per-kind sections (issue #129).

    Result is a SchemaDiffResult (helpers.schema_objects): the 'columns'
    kind keeps the legacy report table, every other kind with differing
    rows becomes a titled section. Returns the written path, or None when
    no kind has differences."""
    active = template if template is not None else REPORT_TEMPLATE
    columns, rows = result.kinds.get("columns", ([], []))
    sections = [
        {"title": SCHEMA_SECTION_TITLES[kind], "columns": kind_names, "rows": kind_rows}
        for kind, (kind_names, kind_rows) in result.kinds.items()
        if kind in SCHEMA_SECTION_TITLES and kind_rows
    ]
    if not rows and not sections:
        return None
    result_file = f"{result_dir}{safe_file_stem(table)}.html"
    with open(result_file, "w", encoding="utf-8") as file:
        file.write(active.render(table=table, columns=columns, rows=rows, sections=sections))
        logger.warning(f"Comparing of table {table} finished, schema objects differ...")
        logger.debug(f"Results saved to file {result_file}")
    return result_file


def write_views_report(rows, result_dir, logger) -> str | None:
    """Writes differing views (name + definition) to views.html (issue #129).

    Views are compared at database level, once per run. Returns the written
    path, or None when the compared databases have equal views."""
    if not rows:
        return None
    result_file = f"{result_dir}views.html"
    with open(result_file, "w", encoding="utf-8") as file:
        file.write(
            REPORT_TEMPLATE.render(
                table="Views differing",
                columns=("VIEW_NAME", "VIEW_DEFINITION"),
                rows=rows,
                sections=[],
            )
        )
        logger.warning("Views differ between the compared databases...")
        logger.debug(f"Results saved to file {result_file}")
    return result_file


def escape_csv_formula(value):
    """Prefixes string values starting with '=' with an apostrophe, so
    Excel treats them as text instead of formulas (CWE-1236, issue #104).
    Other values, including negative numbers and '+' phone-like strings,
    are left untouched."""
    if isinstance(value, str) and value.startswith("="):
        return f"'{value}"
    return value


def write_table_csv(result, table, result_dir, logger, max_rows=0) -> tuple[str | None, bool]:
    """Writes differing rows of one table to a utf-8-sig CSV next to the
    HTML report (issue #104): the file opens in Excel without manual
    encoding settings, None values become the literal NULL, and cell
    values starting with '=' are prefixed with an apostrophe so Excel
    does not execute them as formulas.
    A positive max_rows caps the exported data rows (issue #132): when the
    diff is larger, only the first max_rows rows are written and the file
    ends with a truncation marker row.
    Returns (written path, or None when there are no differing rows,
    True when the export was truncated). Production callers derive the
    truncation flags from diff counts; the returned bool is consumed by
    tests only."""
    columns, rows = result
    if not rows:
        return None, False
    limit = max_rows if max_rows and max_rows > 0 else 0
    truncated = 0 < limit < len(rows)
    csv_file = f"{result_dir}{safe_file_stem(table)}.csv"
    with open(csv_file, "w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(columns)
        for row in (rows[:limit] if limit else rows):
            writer.writerow(
                ["NULL" if value is None else escape_csv_formula(value) for value in row]
            )
        if truncated:
            writer.writerow(
                [
                    escape_csv_formula(
                        f"Truncated: showing first {limit} of {len(rows)} differing rows"
                    )
                ]
            )
            logger.warning(
                f"CSV export for {table} truncated to {limit} of {len(rows)} differing rows"
            )
        else:
            logger.info(f"CSV export for {table} saved to {csv_file}")
    return csv_file, truncated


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


INDEX_TEMPLATE = Environment(autoescape=True).from_string(
    "<!DOCTYPE html>\n"
    "<html>\n"
    "<head>\n"
    '<meta charset="utf-8">\n'
    "<title>Comparison summary</title>\n"
    "<style>\n"
    "table { border-collapse: collapse; }\n"
    "th, td { border: 1px solid #999; padding: 4px 8px; }\n"
    "th { background: #eee; text-align: left; }\n"
    ".missing { color: #b00; }\n"
    "</style>\n"
    "</head>\n"
    "<body>\n"
    "<h1>Comparison summary</h1>\n"
    "<table>\n"
    "<tr><th>Generated</th><td>{{ generated }}</td></tr>\n"
    "<tr><th>Schema checking</th>"
    "<td>{{ 'enabled' if check_schema else 'disabled' }}</td></tr>\n"
    "<tr><th>Comparing time</th><td>{{ comparing_time }}</td></tr>\n"
    "<tr><th>Tables compared</th><td>{{ totals.tables }}</td></tr>\n"
    "<tr><th>Tables with differences</th><td>{{ totals.with_diffs }}</td></tr>\n"
    "<tr><th>Errors</th><td>{{ totals.errors }}</td></tr>\n"
    "</table>\n"
    "{% if views_diff_rows %}"
    "<p>Views differing: {{ views_diff_rows }}"
    '{% if views_link %} &mdash; <a href="{{ views_link }}">views.html</a>{% endif %}</p>\n'
    "{% endif %}"
    "<h2>Tables</h2>\n"
    "<table>\n"
    "<tr><th>Table</th><th>Status</th><th>Schema diff rows</th>"
    "<th>Data diff rows</th><th>Reports</th></tr>\n"
    "{% for row in rows %}"
    "<tr><td>{{ row.table }}</td><td>{{ row.status }}</td>"
    "<td>{{ 'n/a' if row.schema_diff_rows is none else row.schema_diff_rows }}</td>"
    "<td>{{ row.data_diff_rows }}</td>"
    "<td>"
    '{% if row.schema_link %}<a href="{{ row.schema_link }}">schema</a>{% endif %}'
    "{% if row.schema_link and row.data_link %}, {% endif %}"
    '{% if row.data_link %}<a href="{{ row.data_link }}">data</a>{% endif %}'
    '{% if row.csv_link %}, <a href="{{ row.csv_link }}">csv</a>{% endif %}'
    '{% if row.csv_truncated %} <span class="missing">(truncated)</span>{% endif %}'
    "{% if not (row.schema_link or row.data_link) %}&mdash;{% endif %}"
    "</td></tr>\n"
    "{% endfor %}"
    "</table>\n"
    "{% if errors %}"
    "<h2>Errors</h2>\n"
    "<table>\n"
    "<tr><th>Table</th><th>Error</th></tr>\n"
    "{% for table, message in errors.items() %}"
    "<tr><td>{{ table }}</td><td>{{ message }}</td></tr>\n"
    "{% endfor %}"
    "</table>\n"
    "{% endif %}"
    "<h2>Table composition</h2>\n"
    '<p>See details in <a href="inventory.html">inventory.html</a>.</p>\n'
    "{% if inventory.missing_in_prod %}"
    '<p class="missing">Missing in prod (present only in test): '
    "{{ inventory.missing_in_prod | join(', ') }}</p>\n"
    "{% endif %}"
    "{% if inventory.missing_in_test %}"
    '<p class="missing">Missing in test (present only in prod): '
    "{{ inventory.missing_in_test | join(', ') }}</p>\n"
    "{% endif %}"
    "{% if inventory.skipped_with_reason %}"
    "<p>Skipped from comparing (different structure): "
    "{% for table, reason in inventory.skipped_with_reason.items() %}"
    "{{ table }} ({{ reason }}){% if not loop.last %}, {% endif %}"
    "{% endfor %}</p>\n"
    "{% endif %}"
    "{% if inventory.structure_drift %}"
    "<p>Included with different structure (compared anyway): "
    "{% for table, reason in inventory.structure_drift.items() %}"
    "{{ table }} ({{ reason }}){% if not loop.last %}, {% endif %}"
    "{% endfor %}</p>\n"
    "{% endif %}"
    "{% if not (inventory.missing_in_prod or inventory.missing_in_test "
    "or inventory.skipped_with_reason or inventory.structure_drift) %}"
    "<p>All compared tables are present in both databases and have matching structures.</p>\n"
    "{% endif %}"
    "</body>\n"
    "</html>\n"
)


def write_index_report(index, result_dir, logger) -> str:
    """Writes the summary page (index.html) with the full run picture — issue #102.

    Index keys: generated, check_schema, comparing_time, totals
    ({tables, with_diffs, errors}), rows (per-table entries: table, status,
    schema_diff_rows, data_diff_rows, schema_link, data_link), errors and
    inventory (same keys as inventory.html). Returns the written path."""
    result_file = f"{result_dir}index.html"
    with open(result_file, "w", encoding="utf-8") as file:
        file.write(INDEX_TEMPLATE.render(**index))
    logger.info(f"Comparison summary saved to {result_file}")
    return result_file
