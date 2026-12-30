from __future__ import annotations

import logging
from pathlib import Path
from collections.abc import Generator
from typing import Any
from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

AQUILA_SCHEMAS = ("reference", "market", "research", "ai", "system", "mart")
SQLITE_SCHEMA_TRANSLATE_MAP = {schema: None for schema in AQUILA_SCHEMAS}


class Base(DeclarativeBase):
    pass


class DatabaseRuntime:
    def __init__(self) -> None:
        self.engine: Engine | None = None
        self.session_factory: sessionmaker[Session] | None = None
        self.active_url: str = ""
        self.dialect_name: str = ""
        self.fallback_active: bool = False
        self.fallback_reason: str | None = None

    def configure(self, url: str | None = None, settings: Settings | None = None) -> Engine:
        cfg = settings or get_settings()
        target_url = url or cfg.database_url
        self.fallback_active = False
        self.fallback_reason = None

        if target_url.startswith("postgresql") and "CHANGE_ME" in target_url and cfg.aquila_allow_sqlite_fallback:
            self.fallback_active = True
            self.fallback_reason = (
                "DATABASE_URL still uses placeholder credentials ('CHANGE_ME'); "
                "using local SQLite WAL storage with schema_translate_map until PostgreSQL credentials are set in .env."
            )
            target_url = cfg.resolved_sqlite_url

        engine = self._build_engine(target_url)
        if target_url.startswith("postgresql") and cfg.aquila_allow_sqlite_fallback and url is None:
            try:
                with engine.connect() as conn:
                    conn.execute(text("SELECT 1"))
            except Exception as exc:
                logger.warning("PostgreSQL unreachable (%s); activating SQLite WAL fallback.", exc)
                engine.dispose()
                self.fallback_active = True
                self.fallback_reason = f"PostgreSQL connection failed ({exc.__class__.__name__}); using local SQLite WAL fallback."
                target_url = cfg.resolved_sqlite_url
                engine = self._build_engine(target_url)

        self.engine = engine
        self.active_url = target_url
        self.dialect_name = engine.dialect.name
        self.session_factory = sessionmaker(
            bind=engine,
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
        return engine

    def _build_engine(self, target_url: str) -> Engine:
        if target_url.startswith("sqlite"):
            connect_args: dict[str, Any] = {"check_same_thread": False, "timeout": 30}
            engine = create_engine(
                target_url,
                connect_args=connect_args,
                execution_options={"schema_translate_map": SQLITE_SCHEMA_TRANSLATE_MAP},
                future=True,
            )

            @event.listens_for(engine, "connect")
            def _set_sqlite_pragma(dbapi_connection: Any, _connection_record: Any) -> None:
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON;")
                cursor.execute("PRAGMA journal_mode=WAL;")
                cursor.execute("PRAGMA synchronous=NORMAL;")
                cursor.execute("PRAGMA busy_timeout=30000;")
                cursor.close()

            return engine

        return create_engine(
            target_url,
            pool_pre_ping=True,
            future=True,
        )


db_runtime = DatabaseRuntime()


def get_engine() -> Engine:
    if db_runtime.engine is None:
        db_runtime.configure()
    assert db_runtime.engine is not None
    return db_runtime.engine


def get_session_factory() -> sessionmaker[Session]:
    if db_runtime.session_factory is None:
        db_runtime.configure()
    assert db_runtime.session_factory is not None
    return db_runtime.session_factory


def get_db() -> Generator[Session, None, None]:
    factory = get_session_factory()
    session = factory()
    try:
        yield session
    finally:
        session.close()


def initialize_database(engine: Engine | None = None) -> None:
    """
    Applies Alembic migrations programmatically to `head` when initializing the active runtime engine,
    and ensures any pre-existing un-stamped SQLite databases are cleanly upgraded and stamped to head.
    """
    from app.models import entities  # noqa: F401

    eng = engine or get_engine()
    api_root = Path(__file__).resolve().parents[2]
    alembic_ini = api_root / "alembic.ini"

    if eng is db_runtime.engine and alembic_ini.exists():
        try:
            alembic_cfg = AlembicConfig(str(alembic_ini))
            alembic_cfg.set_main_option("script_location", str(api_root / "alembic"))
            # Avoid resetting application root logger during TestClient/lifespan runs
            alembic_cfg.attributes["configure_logger"] = False
            insp = inspect(eng)
            existing_tables = set(insp.get_table_names())
            if "securities" in existing_tables and "alembic_version" not in existing_tables:
                # Pre-v1.3 database created before programmatic Alembic boot: create new tables & stamp head
                Base.metadata.create_all(bind=eng)
                ensure_mart_views(eng)
                command.stamp(alembic_cfg, "head")
                return
            command.upgrade(alembic_cfg, "head")
            ensure_mart_views(eng)
            return
        except Exception as exc:
            logger.warning("Programmatic Alembic upgrade fallback triggered (%s); syncing metadata.", exc)

    if eng.dialect.name == "postgresql":
        with eng.begin() as conn:
            for schema in AQUILA_SCHEMAS:
                conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
    Base.metadata.create_all(bind=eng)
    ensure_mart_views(eng)


def ensure_mart_views(engine: Engine) -> None:
    is_pg = engine.dialect.name == "postgresql"
    p_ref = "reference." if is_pg else ""
    p_mkt = "market." if is_pg else ""
    p_res = "research." if is_pg else ""
    p_mart = "mart." if is_pg else "mart_"

    views_sql = [
        f"""
        CREATE VIEW IF NOT EXISTS {p_mart}v_securities_overview AS
        SELECT
            s.security_id,
            s.canonical_symbol,
            s.company_name,
            s.cik,
            s.exchange_code,
            s.asset_type,
            s.sector,
            s.industry,
            s.currency,
            s.status
        FROM {p_ref}securities s
        """,
        f"""
        CREATE VIEW IF NOT EXISTS {p_mart}v_backtest_leaderboard AS
        SELECT
            b.backtest_id,
            b.name,
            b.benchmark_symbol,
            b.start_date,
            b.end_date,
            b.rebalance_frequency,
            b.execution_rule,
            b.commission_bps,
            b.slippage_bps,
            b.status,
            b.created_at
        FROM {p_res}backtest_runs b
        """,
        f"""
        CREATE VIEW IF NOT EXISTS {p_mart}v_latest_filings AS
        SELECT
            f.filing_id,
            f.security_id,
            f.cik,
            f.accession_no,
            f.form_type,
            f.filing_date,
            f.accepted_at,
            f.filing_url
        FROM {p_mkt}filings f
        """,
    ]

    with engine.begin() as conn:
        for raw_sql in views_sql:
            stmt = raw_sql
            if is_pg:
                stmt = raw_sql.replace("CREATE VIEW IF NOT EXISTS", "CREATE OR REPLACE VIEW")
            conn.execute(text(stmt))
