# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.10.0] - 2026-12-27

### Added

- Table inventory: composition mismatches (tables missing on either side)
  reported in `summary.json` and a dedicated `inventory.html` (#101, #113).
- Summary page `index.html` linking all result reports of a run (#102, #114).
- `fail_fast` option is wired up; dead UI options removed
  (fail_fast / check_reports / check_entities / radios) (#103, #115).
- Headless mode: `--fail-on-diff` exits with code 2 when differences are
  found (#106, #116).
- CSV export of differing rows: `--export-csv` / `Export CSV` checkbox;
  utf-8-sig files with formula-injection guard (#104, #117).
- Key-based table comparison: config `keys` classifies rows as
  missing in test / missing in prod / updated, `comparing_step` batching,
  per-table timeout and cancellation from the progress window (#107, #120).
- Secure credentials: `${VAR}` environment references in passwords,
  `--ask-password` prompt in headless mode, connection-error masking (#108, #121).
- GUI: engine selector (mysql/postgres) in the connection form and
  File -> Open Recent configuration menu (#109, #122).
- SQLite file databases as comparison sources (#110, #123).
- Custom jinja2 report templates (#111, #124).
- Docker CLI image published to GHCR with volume-based e2e proof (#112, #125).
- TLS and connect-timeout connection options: `sslmode`/`sslrootcert`
  (postgres), `ssl_ca` with certificate verification (mysql),
  common `connect_timeout` (#127, #138).

### Changed

- Coverage metrics scoped per CI job: the ui job covers UI modules,
  the unit job omits UI; thresholds derived from scoped baselines (#118, #119).
- Packaging pipeline hardened: deb build + install test, Windows installer
  smoke tests, bundle content verification against silent PyInstaller misses
  (#98, #99).

### Security

- All connections to compared databases are opened in read-only mode:
  DuckDB `ATTACH ... READ_ONLY`, MySQL session read only, PostgreSQL
  `default_transaction_read_only=on`, SQLite `PRAGMA query_only` (#126, #137).
- Passwords are kept out of configs, logs and error messages (#108, #121).

## [0.9.2] - 2026-12-25

### Fixed

- Windows installer installs per-machine, so the uninstall entry is visible
  in "Apps & features" for all users.

## [0.9.1] - 2026-12-25

### Fixed

- Windows packaging: restored the hand-maintained `pyqt5-qt5` win32 pin and
  stronger package smoke tests.
- Bundle content check: the duckdb extension is detected at the `_internal`
  root.

## [0.9.0] - 2026-12-25

### Added

- First stable line of the reworked comparator: schema and data comparison
  for MySQL and PostgreSQL, powered by DuckDB `EXCEPT ALL`.
- GUI (PyQt5) and headless mode writing machine-readable `summary.json`.
- HTML reports per table and per result directory.
- Packaging: deb package and Windows installer (Inno Setup) with smoke tests.
- CI gates: pytest, pylint, mypy, black, coverage, complexity, SonarCloud
  quality gate; nightly run.
- Integration tests against mysql/postgres in docker compose, plus sqlite,
  docker and error-path e2e jobs.

[0.10.0]: https://github.com/Jiggalag713/db_comparator/compare/v0.9.2...v0.10.0
[0.9.2]: https://github.com/Jiggalag713/db_comparator/compare/v0.9.1...v0.9.2
[0.9.1]: https://github.com/Jiggalag713/db_comparator/compare/v0.9.0...v0.9.1
[0.9.0]: https://github.com/Jiggalag713/db_comparator/compare/0.0.2...v0.9.0
