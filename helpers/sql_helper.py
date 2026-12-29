"""Module contains implementation of class, intended to work with SQL"""

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Dict
import sqlalchemy
from sqlalchemy import create_engine, event, exc, text
from sqlalchemy.engine import Engine, URL
from sqlalchemy.pool import NullPool

from helpers.credentials import expand_password

# Server-side enforcement that connections made by the comparator only read
# (issue #126): the tool never writes to the databases it compares.
_READONLY_CONNECT_ARGS = {
    "mysql+pymysql": {"init_command": "SET SESSION TRANSACTION READ ONLY"},
    "postgresql+psycopg": {"options": "-c default_transaction_read_only=on"},
}


def _readonly_sqlite_connect(dbapi_connection, _connection_record) -> None:
    """Blocks writes on every pooled sqlite connection (issue #126)"""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA query_only = ON")
    finally:
        cursor.close()


def connect_timeout_value(credentials, logger=None) -> int | None:
    """Parses the optional connect_timeout into a positive int, None otherwise (issue #127).

    The option only shortens the connect wait, so an invalid value is
    ignored with a warning instead of disabling the comparison."""
    raw = credential_options(credentials).connect_timeout
    if raw is None or raw == "":
        return None
    if isinstance(raw, int) and not isinstance(raw, bool):
        if raw > 0:
            return raw
    elif isinstance(raw, str) and raw.isdigit() and int(raw) > 0:
        return int(raw)
    if logger is not None:
        logger.warning(f"Ignoring invalid connect_timeout value: {raw!r}")
    return None


def tls_connect_args(credentials, dialect: str, logger=None) -> dict:
    """Builds optional TLS and connect-timeout connect_args (issue #127).

    Postgres accepts libpq names (sslmode, sslrootcert); MySQL (PyMySQL)
    verifies the server certificate against ssl_ca when one is provided.
    Keys are optional: credentials without them produce an empty dict,
    so existing configs keep working unchanged."""
    args: dict = {}
    options = credential_options(credentials)
    if dialect.startswith("postgresql"):
        if options.sslmode:
            args["sslmode"] = options.sslmode
        if options.sslrootcert:
            args["sslrootcert"] = options.sslrootcert
    elif dialect.startswith("mysql"):
        if options.ssl_ca:
            args["ssl_ca"] = options.ssl_ca
            args["ssl_verify_cert"] = True
    timeout = connect_timeout_value(credentials, logger)
    if timeout is not None:
        args["connect_timeout"] = timeout
    return args


class SqlAlchemyHelper:
    """Class implements work with SQL"""

    def __init__(self, credentials, logger):
        self.meta = sqlalchemy.schema.MetaData()
        self.credentials = credentials
        self.logger: logging.Logger = logger
        self.engine: sqlalchemy.engine.Engine | None = self.get_engine()
        self.databases: List[str] = self.get_databases()
        self.tables = self.get_tables()

    def _connect_args(self, dialect: str) -> dict:
        """Merges read-only defaults, TLS options and the pg_schema
        search_path (issue #135) into one connect_args dict"""
        connect_args = {
            **_READONLY_CONNECT_ARGS.get(dialect, {}),
            **tls_connect_args(self.credentials, dialect, self.logger),
        }
        search_path = schema_search_path(self.credentials, self.logger)
        if dialect == "postgresql+psycopg" and search_path:
            existing = connect_args.get("options", "")
            connect_args["options"] = f"{existing} -c search_path={search_path}".strip()
        return connect_args

    def get_engine(self) -> sqlalchemy.engine.Engine | None:
        """Method returns engine or None"""
        engine_name = normalize_engine(getattr(self.credentials, "engine", "mysql")) or "mysql"
        if engine_name == "sqlite":
            return self._get_sqlite_engine()
        port = self.get_port()
        if port is None:
            return None
        dialect = get_dialect(self.credentials)
        if dialect is None:
            self.logger.error(
                f"Unknown engine {self.credentials.engine!r}, "
                f"supported: {sorted(DIALECTS)}, engine is not generated..."
            )
            return None
        if all(
            [
                self.credentials.host,
                self.credentials.port,
                self.credentials.user,
                self.credentials.password,
                self.credentials.base,
            ]
        ):
            self.logger.debug(
                f"Engine to {self.credentials.host}:{self.credentials.port}/"
                f"{self.credentials.base} successfully generated with credentials..."
            )
            return create_engine(
                URL.create(
                    dialect,
                    username=self.credentials.user,
                    password=expand_password(self.credentials.password),
                    host=self.credentials.host,
                    port=port,
                    database=self.credentials.base,
                ),
                connect_args=self._connect_args(dialect),
            )
        if all(
            [
                self.credentials.host,
                self.credentials.port,
                self.credentials.user,
                self.credentials.password,
            ]
        ):
            self.logger.debug(
                f"Engine to {self.credentials.host}:{self.credentials.port} "
                f"successfully generated with credentials..."
            )
            return create_engine(
                URL.create(
                    dialect,
                    username=self.credentials.user,
                    password=expand_password(self.credentials.password),
                    host=self.credentials.host,
                    port=port,
                ),
                connect_args=self._connect_args(dialect),
            )
        self.logger.debug("There is no some connection parameters, engine is not generated...")
        self.logger.debug(
            f"host is {self.credentials.host}, port is {self.credentials.port}, "
            f"user is {self.credentials.user}, "
            f"password is ********, db is {self.credentials.base}"
        )
        return None

    def _get_sqlite_engine(self) -> sqlalchemy.engine.Engine | None:
        """Builds a file-backed sqlite engine; base holds the database file path."""
        if not self.credentials.base:
            self.logger.error(
                "SQLite engine requires base to hold the database file path, "
                "engine is not generated..."
            )
            return None
        if not Path(self.credentials.base).is_file():
            # sqlite would silently create an empty database on connect, so
            # a typo in the path would produce a fake 'identical' comparison.
            self.logger.error(
                f"SQLite database file {self.credentials.base} does not exist, "
                "engine is not generated..."
            )
            return None
        self.logger.debug(f"SQLite engine to {self.credentials.base} successfully generated...")
        # NullPool: a fresh connection per checkout, created and closed in the
        # calling thread (pysqlite refuses cross-thread reuse), so parallel
        # comparison works; the read-only PRAGMA is re-applied per connection.
        engine = create_engine(
            URL.create(DIALECTS["sqlite"], database=self.credentials.base),
            poolclass=NullPool,
        )
        event.listen(engine, "connect", _readonly_sqlite_connect)
        return engine

    def get_port(self) -> int | None:
        """Converts credentials port to int, returns None if it is not valid"""
        port = self.credentials.port
        if isinstance(port, int):
            return port
        if isinstance(port, str):
            if not port:
                return None
            if port.isdigit():
                return int(port)
        self.logger.error(f"Invalid port value: {port!r}, engine is not generated...")
        return None

    def get_databases(self) -> List[str]:
        """Method gets database list"""
        if self.engine:
            try:
                with self.engine.connect() as connection:
                    if getattr(self.credentials, "engine", "mysql") == "postgres":
                        rows = connection.execute(
                            text("select datname from pg_database where datistemplate = false")
                        ).fetchall()
                        return [row[0] for row in rows]
            except exc.OperationalError as exception:
                self.logger.error(exception)
                return []
            inspection = sqlalchemy.inspect(self.engine)
            db_list = inspection.get_schema_names()
            if getattr(self.credentials, "engine", "mysql") == "sqlite":
                # sqlite exposes a single 'main' schema; the base is a file
                # path and is never part of the schema list.
                return db_list
            if all([self.credentials.base, db_list]):
                if self.credentials.base not in db_list:
                    self.logger.error(
                        f"Database {self.credentials.base} " f"is not found in database list!"
                    )
            return db_list
        return []

    def get_tables(self) -> Dict[str, List[str]]:
        """Method gets table list for proper database"""
        if isinstance(self.engine, Engine):
            if self.engine.url.database:
                try:
                    self.meta.reflect(bind=self.engine)
                except exc.SQLAlchemyError as exception:
                    self.logger.error(f"Tables reflection failed: {exception}")
                    return {}
                result_tables: Dict[str, List[str]] = {}
                tables = self.meta.tables
                for table_name in tables:
                    columns: List[str] = []
                    table = tables.get(table_name)
                    if isinstance(table, sqlalchemy.Table):
                        for column in table.columns:
                            columns.append(column.name)
                        result_tables.update({table_name: columns})
                return result_tables
        return {}

    def warming_up(self) -> None:
        """Method gets engine, connection, database list and table list for checked database.
        Old engine is disposed and MetaData is reset, so reconnection
        to another database does not merge stale tables."""
        if self.engine is not None:
            self.engine.dispose()
        self.meta = sqlalchemy.schema.MetaData()
        self.engine = self.get_engine()
        self.databases = self.get_databases()
        self.tables = self.get_tables()


@dataclass
class ConnectionOptions:
    """Optional connection options (TLS keys, connect_timeout, pg_schema).

    Empty values keep the connection strings exactly as they were before
    the optional-features landed (issue #127 for TLS, #135 for pg_schema)."""

    sslmode: str = ""
    sslrootcert: str = ""
    ssl_ca: str = ""
    connect_timeout: str | int = ""
    schema: str = ""


def credential_options(credentials) -> ConnectionOptions:
    """Returns the option bundle of the credentials.

    Plain stub credentials (SimpleNamespace in tests) may omit the bundle;
    reading through this helper then yields the all-empty defaults."""
    return getattr(credentials, "options", None) or ConnectionOptions()


@dataclass
class SqlCredentials:
    """Class intended for storing SQL credentials

    A plain configuration holder: connection identity stays flat, while the
    optional TLS / connect-timeout / pg_schema settings (issue #127, #135)
    live in one nested ConnectionOptions bundle."""

    host: str = ""
    port: str | int = ""
    user: str = ""
    password: str = ""
    base: str = ""
    engine: str = "mysql"
    options: ConnectionOptions = field(default_factory=ConnectionOptions)


def validated_pg_schema(value, logger=None) -> str:
    """Returns the schema name when value is a lowercase plain identifier,
    else an empty string with a warning (issue #135): spaces and dashes
    would break the libpq options GUC string and the quoted three-part
    names, and a mixed-case name would be lowercased by the GUC parser
    while the quoted data-path names would keep the case."""
    schema = str(value or "").strip()
    if schema and not re.fullmatch(r"[a-z_][a-z0-9_$]*", schema):
        if logger:
            logger.warning(
                "pg_schema %r is not a lowercase plain identifier, falling back to 'public'",
                schema,
            )
        return ""
    if len(schema) > 63:  # PostgreSQL truncates identifiers to NAMEDATALEN - 1
        if logger:
            logger.warning("pg_schema %r is longer than 63 characters, falling back to 'public'")
        return ""
    return schema


def schema_search_path(credentials, logger=None) -> str:
    """Validated '<schema>,public' search_path for the credentials (#135).

    Returns an empty string when no schema is configured (default public
    behavior) or when the value is not a plain identifier."""
    schema = validated_pg_schema(credential_options(credentials).schema, logger)
    return f"{schema},public" if schema else ""


DIALECTS: Dict[str, str] = {
    "mysql": "mysql+pymysql",
    "postgres": "postgresql+psycopg",
    "sqlite": "sqlite+pysqlite",
}


def get_dialect(credentials) -> str | None:
    """Maps the credentials engine name to a SQLAlchemy dialect+driver string"""
    engine_name = normalize_engine(getattr(credentials, "engine", "mysql")) or "mysql"
    dialect = DIALECTS.get(str(engine_name))
    if dialect is None:
        return None
    return dialect


def normalize_engine(value) -> str | None:
    """Lower-cases engine names and maps 'postgresql' to 'postgres' (U10)"""
    if isinstance(value, str):
        value = value.strip().lower()
        if value == "postgresql":
            return "postgres"
    return value
