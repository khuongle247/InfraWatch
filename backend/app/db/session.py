from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker
from app.core.config import settings

@lru_cache
def sync_session_factory():
    url = make_url(settings.DATABASE_URL).set(drivername="postgresql+psycopg2")
    return sessionmaker(autoflush=False, bind=create_engine(url, pool_pre_ping=True))

async_database_url = make_url(settings.DATABASE_URL).set(drivername="postgresql+asyncpg")
async_engine = create_async_engine(async_database_url, pool_pre_ping=True)
AsyncSessionLocal = async_sessionmaker(async_engine, expire_on_commit=False)
