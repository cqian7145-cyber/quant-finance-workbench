from __future__ import annotations

from logging.config import fileConfig
from alembic import context
from sqlalchemy import pool
from app.db.session import AQUILA_SCHEMAS, Base, SQLITE_SCHEMA_TRANSLATE_MAP, db_runtime, get_engine
from app.models import entities  # noqa: F401

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    engine = get_engine()
    is_sqlite = engine.dialect.name == "sqlite"
    context.configure(
        url=db_runtime.active_url,
        target_metadata=target_metadata,
        literal_binds=True,
        include_schemas=not is_sqlite,
        render_as_batch=is_sqlite,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = get_engine()
    is_sqlite = connectable.dialect.name == "sqlite"
    with connectable.connect() as connection:
        if is_sqlite:
            connection = connection.execution_options(schema_translate_map=SQLITE_SCHEMA_TRANSLATE_MAP)
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_schemas=not is_sqlite,
            render_as_batch=is_sqlite,
            poolclass=pool.NullPool,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
