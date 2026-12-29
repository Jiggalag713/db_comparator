# dbComparator

[![Quality Gate Status](https://sonarcloud.io/api/project_badges/measure?project=Jiggalag713_db_comparator&metric=alert_status)](https://sonarcloud.io/summary/overall?id=Jiggalag713_db_comparator)
[![Bugs](https://sonarcloud.io/api/project_badges/measure?project=Jiggalag713_db_comparator&metric=bugs)](https://sonarcloud.io/summary/overall?id=Jiggalag713_db_comparator)
[![Code Smells](https://sonarcloud.io/api/project_badges/measure?project=Jiggalag713_db_comparator&metric=code_smells)](https://sonarcloud.io/summary/overall?id=Jiggalag713_db_comparator)

Application for comparing MySQL and PostgreSQL databases and viewing differences.

Release history and notable changes are documented in [CHANGELOG.md](CHANGELOG.md).

- Schema comparison via `information_schema` (configurable column set).
- Data comparison via [duckdb](https://duckdb.org) — symmetric row diff (`EXCEPT`-based, `NULL`-safe, spill-to-disk for large tables).
- HTML report per table (Jinja2, autoescaped) + `summary.json` with per-table diff row counts.
- Table inventory: tables missing in prod/test, tables skipped for different
  structures and explicitly included tables with different structures are
  reported in `summary.json` (`inventory` section) and `inventory.html`
  instead of being silently dropped.
- Summary page `index.html` in every result directory: full run picture with
  per-table statuses, diff counts, links to detail reports, errors and
  composition mismatches.
- `Only first error` option stops comparing after the first failed table;
  tables not reached are marked `Skipped (not compared)` on the summary page
  (closing the progress window also cancels the run the same way). The
  `Reports` / `Entities and others` checkboxes and the report-type radio
  buttons are hidden from the UI (the engine never used them); config keys
  are still accepted and round-tripped for compatibility.
- Key-based comparison: configure `keys` (global `default` entry and/or
  per-table, e.g. `{"orders": ["order_id"], "default": ["id"]}`) to classify
  differing rows in reports as `missing in test` / `missing in prod` /
  `updated` instead of the plain symmetric diff. Without keys nothing
  changes. Optional `comparing_step` (rows per fetch batch) and
  `table_timeout` (minutes, per table) revive in the Advanced window.
- GUI (PyQt5) and headless mode with exit codes (`--fail-on-diff` reports
  differences as exit 2 for cron/CI gates) and CSV export of differing rows
  (`--export-csv` / `Export CSV` checkbox, utf-8-sig).
- The database engine (`mysql` / `postgres`) is selected per side (prod/test)
  directly in the main window; the choice round-trips through saved configs.
  Configs without an `engine` field default to `mysql`.
- Connection inputs of each side are grouped into `Source` and `Target`
  blocks on the main window (issue #149).
- `File → Open Recent` remembers the last opened configuration files
  (deduplicated, most recent first, capped at 6) between application runs.
- Schema check goes beyond columns: indexes, PK/UNIQUE/FOREIGN KEY
  constraints, triggers and views are compared too (issue #129). Each kind
  has a checkbox in the main window (`Compare indexes`, `Compare constraints`,
  `Compare triggers`, `Compare views`, all on by default) and round-trips
  through saved configs; divergences appear as extra sections in the schema
  report and count towards `schema_diff_rows` (views are compared at
  database level and reported in `views.html` + the summary `views_diff_rows`).
  Limitations: sqlite CHECK constraints, expression indexes and mysql CHECK
  constraints are not compared.

## Requirements

1. Python 3.12+. Ubuntu:

```
sudo apt-get install python3
```

2. Install [docker](https://www.digitalocean.com/community/tutorials/how-to-install-and-use-docker-on-ubuntu-22-04) and [docker compose](https://www.digitalocean.com/community/tutorials/how-to-install-and-use-docker-compose-on-ubuntu-22-04) (needed for integration tests).

3. Install [poetry](https://python-poetry.org):

```
pipx install poetry
```

4. Install dependencies

```
poetry install
```

## Running

GUI mode:

```
python3 main_file.py
```

Headless mode:

```
poetry run python3 headless.py --config ./resources/properties/integration_tests
```

Exit codes: `0` — the run succeeded (identical databases, or differences
without `--fail-on-diff`), `1` — run failure (connection, configuration or
per-table errors), `2` — differences found when `--fail-on-diff` is set
(any table with schema/data diff rows or tables missing on either side).
The flag is opt-in, so existing consumers of `exit 0` are not affected.

JUnit XML for CI dashboards: pass `--junit-out <file>` to also write the
run as a JUnit XML report. Every compared table becomes a testsuite with
`schema` and `data` testcases — differences and per-table errors are
reported as failures, checks that did not run (schema comparing disabled,
or remaining tables after `fail_fast`) as skipped. Missing-table
inventories (tables absent on one side) fail a `db_comparator.inventory`
suite, matching the `--fail-on-diff` exit code. Run-level failures
(connection, configuration) become failures of a single `db_comparator`
testsuite, so a JUnit-only consumer still sees a red run whenever the
exit code is not 0. The report is written even when the run aborts early,
and a write failure is logged without changing the exit code.

CSV export: pass `--export-csv` (or enable the `Export CSV` checkbox in the
GUI) to write `<result_dir>/data/<table>.csv` for every table with differing
rows, next to its HTML report. Files are utf-8-sig (Excel opens them without
manual encoding settings) and `NULL` values are written as the literal
`NULL`; the summary page links each CSV next to its `data` report.

To stay safe in Excel, cell values starting with `=` are prefixed with an
apostrophe (`'=SUM(...)` is shown as text, not executed as a formula).
Negative numbers and `+`-prefixed strings are written unchanged; note that
the apostrophe is an Excel UI convention — tools like pandas see it as part
of the value.

The `csv_max_rows` constant caps the CSV size on giant diffs (issue #132):
when a table has more differing rows than the limit, only the first
`csv_max_rows` rows are written and the file ends with a marker row
(`Truncated: showing first N of M differing rows`), the same note appears
next to the csv link on the summary page and as the `csv_truncated` flag in
`summary.json` — `data_diff_rows` always keeps the true diff size. The
default `0` (or an absent/invalid value) keeps the export unlimited.

The configuration file is a JSON with `prod.*` and `test.*` sections
(`host`, `port`, `user`, `password`, `base`) plus comparison settings.
See example configs in `resources/properties/integration_tests`

### Configuration reference

Every top-level configuration key, its type and its default. Unknown keys
produce a warning (in the log and in the GUI) and are ignored (#133);
the comparison settings below are written by **File → Save**.

Connection settings (both `prod.*` and `test.*`):

| Key | Type | Default | Notes |
| --- | --- | --- | --- |
| `prod.host` / `test.host` | string | empty | server host |
| `prod.port` / `test.port` | integer | engine default | server port |
| `prod.user` / `test.user` | string | empty | login; can be kept out of the file (see below) |
| `prod.password` / `test.password` | string | empty | password; can be kept out of the file (see below) |
| `prod.base` / `test.base` | string | empty | database name; for SQLite — path to the database file |
| `prod.engine` / `test.engine` | string | empty | `mysql`, `postgres` or `sqlite` |
| `prod.sslmode` / `test.sslmode` | string | empty | **postgres only**: `disable`, `allow`, `prefer`, `require`, `verify-ca`, `verify-full` |
| `prod.sslrootcert` / `test.sslrootcert` | string | empty | **postgres only**: path to the CA certificate |
| `prod.ssl_ca` / `test.ssl_ca` | string | empty | **mysql only**: path to the CA certificate |
| `prod.connect_timeout` / `test.connect_timeout` | integer | engine default | **postgres/mysql**: connection timeout, seconds (not applied by the mysql ATTACH data path) |

Comparison settings:

| Key | Type | Default | Notes |
| --- | --- | --- | --- |
| `included` / `included_tables` | object `{"table": ["col", ...]}` | `{}` | keys are the tables to compare (only keys are read; values mirror the reflected column list saved by **File → Save**); a plain list of names is also accepted |
| `excluded` / `excluded_tables` | object | `{}` | tables to skip; same formats as `included` |
| `excluded_columns` | list | `[]` | columns excluded from data comparison everywhere |
| `check_schema` | bool | `true` | compare table schemas (columns, types) |
| `check_indexes` | bool | `true` | compare indexes (part of the schema check) |
| `check_constraints` | bool | `true` | compare PK/UNIQUE/FOREIGN KEY constraints (part of the schema check) |
| `check_triggers` | bool | `true` | compare triggers (part of the schema check) |
| `check_views` | bool | `true` | compare views (part of the schema check) |
| `check_reports` | bool | `true` | compare report tables |
| `check_entities` | bool | `true` | compare entities and others |
| `fail_fast` | bool | `false` | stop after the first error |
| `export_csv` | bool | `false` | write CSV files with differing rows next to the HTML reports |
| `report_check_type` | string | `detailed` | report granularity: `day-sum`, `section-sum` or `detailed` |
| `comparing_step` | integer | `10000` | max records requested in one SQL query per iteration |
| `table_timeout` | integer (minutes) | `5` | stop comparing a single table after this timeout |
| `workers` | integer | `1` | tables compared in parallel, `1` = sequential |
| `csv_max_rows` | integer | `0` | cap on rows written per CSV export, `0` = unlimited |
| `pg_schema` | string | empty | **postgres only**: non-public schema compared on both sides; empty = `public` (#135). Must be a lowercase identifier (max 63 chars); tables compared in one run live in this schema (a table name should exist in only one of `<pg_schema>` / `public`); also drives the connection `search_path`, so tables appear without a schema prefix |
| `schema_columns` | list | information_schema subset | columns compared during the schema check; do not change unless sure |
| `keys` | object | `{}` | key columns per table (`{"orders": ["id"], "default": ["id"]}`) enabling row-level diff |
| `watermarks` | object | `{}` | watermark column per table + optional `"default"` for incremental comparison (#131) |
| `checksums` | object | `{}` | per-table `true`/`false` (+ `"default"`) enabling PK-range checksum mode (#131) |
| `language` | string | `en` | UI language: `en` or `ru` (#142) |
| `report_template` | string | built-in | path to a custom jinja2 report template (#111) |
| `logging_level` | integer or level name | `DEBUG` | log level: `CRITICAL`, `ERROR`, `WARNING`, `INFO`, `DEBUG`, `NOTSET` (saved as the numeric level, e.g. `10` for `DEBUG`) |

Legacy keys `depth_report_check`, `retry_attempts` and `strings_amount`
are still read and written for backward compatibility but have no effect
(issue #103 removed them from the UI).

### Connections are read-only

The comparator never writes to the databases it compares, and this is
enforced at the connection level, not by convention:

- DuckDB `ATTACH` requests carry the `READ_ONLY` flag for every engine.
- MySQL engines open sessions with `SET SESSION TRANSACTION READ ONLY`,
  PostgreSQL engines with `default_transaction_read_only = on`, and
  sqlite connections with `PRAGMA query_only = ON`. A write attempt
  through a comparator connection is rejected by the database itself.

The e2e CI jobs prove this: `tests/integration/verify_readonly.py` attaches
the fixture sqlite, mysql and postgres databases and fails the job unless
every write attempt is rejected by the database itself.

### TLS and connection timeouts

Optional config keys per instance (`prod.*` / `test.*`). They are only
rendered into the connection strings when set, so existing configs keep
working unchanged:

| Key | Engines | Meaning |
| --- | --- | --- |
| `sslmode` | postgres | libpq SSL mode: `disable`, `allow`, `prefer`, `require`, `verify-ca`, `verify-full` |
| `sslrootcert` | postgres | path to the trusted CA certificate file |
| `ssl_ca` | mysql | path to the CA certificate file; enabling it turns on server certificate verification |
| `connect_timeout` | mysql, postgres | connection timeout in seconds (integer); invalid values are ignored with a warning. Applies to the SQLAlchemy engines and to the postgres ATTACH string; the duckdb mysql extension has no connect-timeout option |

Example:

```json
{
  "prod.engine": "postgres",
  "prod.host": "db.corp.example",
  "prod.sslmode": "verify-full",
  "prod.sslrootcert": "C:/certs/corp-ca.pem",
  "prod.connect_timeout": 10,
  "test.engine": "mysql",
  "test.host": "mysql.corp.example",
  "test.ssl_ca": "C:/certs/corp-ca.pem",
  "test.connect_timeout": "10"
}
```

The parameters reach both connection stacks: SQLAlchemy engines receive
them as driver `connect_args` (PyMySQL also sets `ssl_verify_cert`), and
DuckDB `ATTACH` strings carry libpq parameters (`sslmode='...'`,
`sslrootcert='...'`, `connect_timeout='...'`) for postgres and URI
attributes (`ssl-mode=verify_ca&ssl-ca=...&connect-timeout=...`) for mysql.

### Keeping passwords out of config files

Passwords never need to be stored as plaintext in a JSON config:

- **Environment variables**: write `${VAR}` as the `password` value, e.g.
  `"password": "${DB_PASSWORD}"`. At connection time the placeholder is
  expanded from the environment; a missing variable fails the run with
  `Environment variable DB_PASSWORD referenced in the password is not set`.
  The config file itself keeps the literal `${VAR}` when saved from the GUI.
- **Prompting**: run headless with `--ask-password` and the tool asks for
  the prod and test passwords with `getpass` (hidden input). An empty
  answer keeps the value from the config file.

Connection errors are sanitized: DuckDB `ATTACH` failures re-raise with the
connection string masked (`***` instead of the password), so plaintext
passwords never reach logs, `summary.json` or report files. Do not commit
config files containing plaintext passwords.
(headless) and `resources/properties/integration_tests_ui` (GUI).

To compare PostgreSQL instead of MySQL, set `prod.engine` and `test.engine`
to `postgres` (default is `mysql`).

### SQLite file databases

`engine` may also be `sqlite` — both sides can be plain local database
files, no server required:

```json
{
  "prod.engine": "sqlite",
  "prod.base": "/data/prod.db",
  "test.engine": "sqlite",
  "test.base": "/data/test.db"
}
```

- `base` holds the database **file path** (absolute, or relative to the
  working directory); `host`, `port`, `user` and `password` are unused.
- Schema metadata comes from `PRAGMA table_info`; for schema comparison set
  `schema_columns` to `["COLUMN_NAME", "ORDINAL_POSITION", "IS_NULLABLE", "DATA_TYPE"]`.
- Data comparison attaches the files through the DuckDB sqlite extension
  (installed automatically on first use); key-based comparison (`keys`)
  works the same as for server engines.

Results (the `index.html` summary page, HTML reports, `inventory.html` and
`summary.json`) are written to the result directory (see `configuration/directories.py`).

### Parallel table comparison

Tables are compared one at a time by default. Set the `workers` option to
compare several tables at once:

- config key `"workers": 4` (constants) or the **Workers** dropdown in the
  main window, populated with `1..N` where `N` is the number of CPUs
  detected on the machine; values above `N` (or invalid ones) are clamped
  to `N`/`1` with a warning in the logs;
- `workers` = 1 keeps the sequential behavior byte-for-byte, so existing
  configs run unchanged;
- with `workers` > 1 the results, `summary.json` and reports are identical
  to a sequential run; `fail_fast` stops new tables from starting as soon
  as an error appears, cancellation still works between tables, and the
  progress bar counts finished tables instead of a table position;
- each worker opens its own database connections, so the server-side
  connection count grows with `workers`; SQLite sources use a
  no-pool engine (a fresh read-only connection per checkout) to stay
  thread-safe.

### Incremental comparison of very large tables

Two optional modes (issue #131) skip work for tables whose old rows did
not change. Both are configured per table with a `default` fallback,
mirroring the `keys` option:

```json
{
  "keys": {"orders": ["order_id"], "default": ["id"]},
  "watermarks": {"orders": "updated_at", "default": "id"},
  "checksums": {"orders": true, "default": false}
}
```

**Watermark mode.** A watermark column (a monotonically growing key or
date, e.g. `updated_at` or an autoincrement `id`) plus a stored mark
compare only rows with `column > mark` on both sides; the fresh maximum
is stored after every run in `watermark_marks.json` inside the
application service directory (`C:\comparator\` on Windows,
`~/comparator/` on Linux/macOS). The
first run of a table compares fully (there is no mark yet). Accuracy
trade-off, documented deliberately: rows inside the watermark window
are visible, so `UPDATE`s and `DELETE`s of older rows are missed while
the mark does not move backwards — use watermark mode for append-only
tables or maintain the watermark column on updates. A corrupt or
missing marks file degrades to full comparisons.

**Checksum mode.** Before the full comparison both sides are aggregated
into 4..64 hash buckets (by the configured key columns; the more rows,
the more buckets). Buckets whose row counts and hash sums are equal on
both sides are treated as identical (modulo hash collisions), and the
full classified comparison runs only over the differing buckets. A table
whose buckets all match
is skipped entirely, so a repeated run on an unchanged table finishes
orders of magnitude faster with no accuracy loss beyond those
collisions. Checksum mode
requires key columns for the table; without them it falls back to the
full comparison with a warning. Hashes are computed inside one DuckDB
session, so the
result does not depend on cross-database hash portability.

A table can use both options: watermark mode takes priority once a mark
is stored, checksum mode otherwise. Marks are updated under a lock, so
parallel workers (#130) can share the file safely.

### Custom report templates

The HTML report of every differing table is rendered with a built-in jinja2
template. A custom template can be supplied through the `report_template`
config key (path to a file, absolute or relative to the working directory):

```json
{
  "report_template": "/home/user/report_template.html"
}
```

The template receives three variables:

- `table` — the table name;
- `columns` — list of column names;
- `rows` — list of row tuples; a `None` cell means a SQL `NULL` (the built-in
  template renders it as the text `NULL`).

The built-in template is roughly:

```html
<!DOCTYPE html>
<html>
<head><title>{{ table }}</title></head>
<body>
<h1>{{ table }}</h1>
<table>
<tr>{% for column in columns %}<th>{{ column }}</th>{% endfor %}</tr>
{% for row in rows %}<tr>
{% for value in row %}<td>{{ 'NULL' if value is none else value }}</td>{% endfor %}
</tr>{% endfor %}</table>
</body>
</html>
```

When `report_template` is unset the built-in template is used. A template
that cannot be read (missing file, non-UTF-8 encoding), that has invalid
jinja2 syntax, or that references variables the renderer does not provide
(a typo like `{{ tablee }}`) aborts the run at startup with a clear error
in the `errors` section of the summary (and exit code 1 in headless mode)
instead of failing in the middle of the comparison.

### Interface language

The UI (main window, advanced settings, progress window, dialogs, menus and
tooltips) is localized through the `language` config key:

```json
{
  "language": "ru"
}
```

- supported values are `en` (English, the default) and `ru` (Russian);
- the language can be switched at runtime via **File → Language**
  (English / Русский); the choice is stored in the configuration and is
  saved into config files with **File → Save**;
- an absent or unknown value keeps English, so pre-#142 configs run
  unchanged;
- on a fresh start the UI is English; the language saved in a configuration
  file is applied when that file is loaded via **File → Open** or the
  recent menu (a config without the key keeps the currently active
  language), and unknown values are ignored;
- logs, the HTML reports and `summary.json` stay English regardless of the
  UI language.

## Development

Quality gates (the same ones that run in CI and in pre-commit):

```
make lint        # pylint
make mypy        # mypy
make test        # pytest (unit tests)
make complexity  # xenon + complexipy
make checks      # lint + mypy + test
```

Code formatting is enforced by black (line length 100):

```
poetry run black .
```

Pre-commit hooks (black, pylint, mypy, unit tests, complexity — run on every commit):

```
pre-commit install
```

## UI tests

The Qt GUI test suite lives in `tests/ui` (pytest marker `ui`). Before
running, the tests probe whether a real `QApplication` can start
(`qt_support.qapplication_supported()`): on a machine with a working
desktop they run (Qt is pinned to the `offscreen` platform by default,
override with `QT_QPA_PLATFORM`), on headless machines (containers, CI
agents) they are skipped gracefully instead of crashing the run.

On Windows some PyQt5 wheel builds (e.g. 5.15.11 with Python 3.14) do not
resolve their bundled Qt plugins, and every UI test skips with "Could not
find the Qt platform plugin". `qt_support` detects such layouts and points
`QT_PLUGIN_PATH` at the bundled plugins automatically; if your installation
keeps plugins elsewhere, set `QT_PLUGIN_PATH` manually, e.g.
`setx QT_PLUGIN_PATH "<python>\Lib\site-packages\PyQt5\Qt5\plugins"`.

Run UI tests locally:

```
make test-ui
```

`-rs` is on in this target, so the report shows skip reasons: how many
tests ran, how many were skipped and why. Select or exclude the subset
with the marker:

```
poetry run python -m pytest tests -m ui -vv
poetry run python -m pytest tests -m "not ui" -vv
```

In CI the UI tests always run in the dedicated `ui tests` workflow job
(Ubuntu with Qt system libraries, `QT_QPA_PLATFORM=offscreen`). Coverage
gates are scoped per job and driven by a single source of truth,
`.github/ui-modules.txt`: the UI job measures exactly those modules, the
unit job omits them (`.github/unit.coveragerc`, verified against the list
in CI) — so both percentages stay meaningful as the codebase grows.

## Packaging

Releases are built by the `build packages` workflow. It runs on pushing a
tag `v*` (or manually via `workflow_dispatch`) and produces, per matrix:

- **Linux** — a `.deb` package: PyInstaller onedir bundles (GUI + CLI) are
  staged to `/opt/dbcomparator`, launchers go to `/usr/bin`, a desktop entry
  and icons are installed; then the package is installed and smoke-tested
  inside a disposable `ubuntu:24.04` container.
- **Windows** — an Inno Setup installer (`setup.exe`) bundling the GUI and
  CLI exes with shortcuts and a verified silent install/uninstall run.
  The installer defaults to a per-machine install into `Program Files`
  (`/ALLUSERS`; `/CURRENTUSER` is also available), so the uninstall entry
  always shows up in «Установленные приложения» / Apps & features for
  every user of the machine.

Artifacts are attached to the GitHub Release for the tag.

Uninstalling:

- **Linux** — the deb is a regular dpkg package, so `sudo apt remove
  dbcomparator` (or `apt purge` to also drop config files) / `dpkg -r
  dbcomparator` removes `/opt/dbcomparator`, the `/usr/bin/dbcomparator*`
  launchers, the desktop entry and the icons; the package shows up in
  GNOME Software / Synaptic and its status is visible via `dpkg -s
  dbcomparator`. The CI install test also verifies a clean removal
  (`packaging/deb/install-test.sh`).
- **Windows** — use «Установленные приложения» / Apps & features (the
  entry lives in HKLM and is visible to every user) or run `unins000.exe`
  in the install folder.

Local rebuild hints:

- `pip install pyinstaller==6.22.3` (version is pinned for reproducibility),
  then `pyinstaller packaging/dbcomparator.spec --noconfirm` (and
  `packaging/dbcomparator_cli.spec` for the CLI).
- Regenerate the icon from `resources/slowpoke.png` with
  `python scripts/make_icon.py` (needs Pillow).
- On Windows, if your user name contains non-ASCII characters, build inside
  an ASCII-path venv with copied binaries:
  `py -3 -m venv --copies C:\build_tmp\venv2` — the Qt plugin lookup breaks
  on mojibake'd paths otherwise.
- The deb build and its install test require Linux with docker; the
  installer is compiled with Inno Setup (`iscc packaging/windows/installer.iss`).
- `packaging/windows/installer.iss` supports overriding bundle sources:
  `iscc /DAppSource=dist_gui /DCliSource=dist_cli installer.iss`.

Versions: the deb package reads its version from `pyproject.toml`; the
Windows installer receives it the same way (CI passes
`/DMyAppVersion=<pyproject version>` to iscc — the `#define MyAppVersion`
in `installer.iss` is only the fallback for local builds). Keep
`pyproject.toml` in sync with the git tag when releasing.

### Docker image (headless CLI)

The image on `python:3.12-slim` runs the headless CLI, so pipelines can
compare databases without installing Poetry or Python. It is published
automatically to GHCR on every release:

```
docker pull ghcr.io/jiggalag713/db_comparator:latest
```

Or built locally from the repo root:

```
docker build -t dbcomparator .
```

`docker run` with a config mounted through a volume performs the
comparison and writes the reports into a mounted results directory:

```
docker run --rm \
  -v "$PWD/config.json:/db_comparator/config.json:ro" \
  -v "$PWD/results:/db_comparator/results" \
  -e COMPARATOR_RESULTS_DIR=/db_comparator/results \
  dbcomparator --config ./config.json
```

Notes:

- the CLI is the image entrypoint, so extra args (`--config ...`,
  `--fail-on-diff`, `--export-csv`, `--ask-password`) are appended to it;
- the config path must stay inside the working directory, so mount it
  under `/db_comparator` (the loader refuses paths outside of it);
- `COMPARATOR_RESULTS_DIR` must point into a mounted volume for the
  reports to survive the container; the mounted directory must be
  writable by the container user (`appuser`, uid 1000) — run
  `mkdir -p results && chmod 0777 results` first if needed;
- SQLite databases are supported the same way: mount the `.db` files
  and point the config at their container paths
  (e.g. `/db_comparator/data/prod.db`).

### requirements.txt

`requirements.txt` is generated from `poetry.lock` with

    poetry export -f requirements.txt --only main -o requirements.txt

and is consumed by the Docker image and the packaging workflow
(hash-locked, installed with `--only-binary`). It also carries one
hand-maintained patch: `pyqt5-qt5` is pinned to `5.15.19` for
non-Windows platforms and `5.15.2` for Windows (releases after 5.15.2
ship Linux/macOS wheels only, so a single pin breaks the Windows
build). Re-apply that split after every regeneration — the packaging
workflow fails early with a dedicated check when it is missing.

## Integration tests

Runs the comparator in docker against a disposable MySQL container with
planted data diffs, then verifies `summary.json` against expected values:

```
make run-it-tests
```

The chain: build image → start MySQL (`--wait` until healthy) → apply test
fixtures → run comparator → verify results → tear down.

HTML reports of it-test comparison are saved to `./it-results/`
(see docker compose volumes), comparator output is streamed to console.

Shut down it-test compose manually:

```
make tear-down
```
