import asyncio
import os

from alembic import context
from alembic.util import CommandError
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.models import Base


target_metadata = Base.metadata


def include_object(obj, name, type_, reflected, compare_to):
    return not (type_ == "table" and name == "items" and reflected and compare_to is None)


def get_database_url():
    value = os.getenv("ALEMBIC_DATABASE_URL")
    if not value:
        raise CommandError("Set ALEMBIC_DATABASE_URL to the intended PostgreSQL target.")
    try:
        url = make_url(value)
    except (ArgumentError, ValueError):
        raise CommandError("ALEMBIC_DATABASE_URL is invalid.") from None

    if url.get_backend_name() != "postgresql" or not url.host or not url.database:
        raise CommandError("ALEMBIC_DATABASE_URL must specify a PostgreSQL host and database.")
    if {"database", "dbname", "dsn"} & url.query.keys():
        raise CommandError("Specify the PostgreSQL database in the URL path.")
    if url.database == "InfraWatch":
        raise CommandError("The legacy InfraWatch database is blocked for standalone Alembic.")

    return url.set(drivername="postgresql+asyncpg")


def run_migrations(connection=None):
    options = {
        "target_metadata": target_metadata,
        "include_object": include_object,
        "compare_server_default": True,
    }
    if connection is None:
        context.configure(url=get_database_url(), literal_binds=True, **options)
    else:
        context.configure(connection=connection, **options)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations():
    engine = create_async_engine(get_database_url(), poolclass=NullPool)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


connection = context.config.attributes.get("connection")
if context.is_offline_mode() or connection is not None:
    run_migrations(connection)
else:
    asyncio.run(run_async_migrations())
