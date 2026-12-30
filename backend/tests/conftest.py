import uuid
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

# Settings yêu cầu DATABASE_URL ngay khi import app, kể cả khi unit test mock toàn bộ kết nối.
TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL", "postgresql+asyncpg://postgres:123456@localhost:5432/infra_watch_test"
)
os.environ.setdefault("DATABASE_URL", TEST_DATABASE_URL)

from app.main import app
from app.api.dependencies import get_db
from app.models.infrastructure import Environment, Node
from app.schemas.environment import EnvironmentType

TEST_SCHEMA = f"infrawatch_test_{uuid.uuid4().hex}"
engine_test = create_async_engine(
    TEST_DATABASE_URL,
    poolclass=NullPool,
)
schema_engine = create_async_engine(
    TEST_DATABASE_URL,
    poolclass=NullPool,
    connect_args={"server_settings": {"search_path": TEST_SCHEMA}},
)
TestingSessionLocal = sessionmaker(
    class_=AsyncSession, expire_on_commit=False, join_transaction_mode="create_savepoint"
)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_database():
    """Run the real migration lifecycle in a fresh, disposable schema."""
    async with engine_test.begin() as conn:
        await conn.exec_driver_sql(f'CREATE SCHEMA "{TEST_SCHEMA}"')

    def migrate(connection, migration, revision=None):
        config = Config(Path(__file__).resolve().parents[1] / "alembic.ini")
        config.attributes["connection"] = connection
        if revision is None:
            migration(config)
        else:
            migration(config, revision)

    try:
        async with schema_engine.begin() as conn:
            await conn.run_sync(migrate, command.upgrade, "head")
            await conn.run_sync(migrate, command.check)
        yield
    finally:
        async with schema_engine.begin() as conn:
            await conn.run_sync(migrate, command.downgrade, "base")
            await conn.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
        async with engine_test.begin() as conn:
            await conn.exec_driver_sql(f'DROP SCHEMA "{TEST_SCHEMA}"')
        await schema_engine.dispose()
        await engine_test.dispose()


@pytest_asyncio.fixture
async def db_session():
    """Mỗi test case chạy trong 1 transaction riêng và rollback sau khi xong."""
    async with schema_engine.connect() as connection:
        transaction = await connection.begin()
        async with TestingSessionLocal(bind=connection, info={"schema": TEST_SCHEMA}) as session:
            yield session
        await transaction.rollback()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession):
    """Tạo HTTP AsyncClient gọi thẳng vào FastAPI app."""
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def seed_environments(db_session: AsyncSession):
    """Nạp dữ liệu mẫu Environment (CLOUD, ON_PREM) và Node vào DB test."""
    env_cloud = Environment(
        id=uuid.uuid4(),
        name="AWS Production",
        type=EnvironmentType.CLOUD,
        description="Môi trường Cloud AWS",
        metadata_={"region": "ap-southeast-1"},
    )
    env_onprem = Environment(
        id=uuid.uuid4(),
        name="HCM Core DC",
        type=EnvironmentType.ON_PREM,
        description="Trung tâm dữ liệu vật lý",
        metadata_={"dc": "DC-HCM-01"},
    )
    db_session.add_all([env_cloud, env_onprem])
    await db_session.flush()

    # Tạo 2 node cho AWS Production để test đếm UP / DOWN
    node_1 = Node(
        id=uuid.uuid4(),
        node_id="aws-web-01",
        hostname="web-01",
        ip_address="10.0.1.10",
        environment_id=env_cloud.id,
    )
    node_2 = Node(
        id=uuid.uuid4(),
        node_id="aws-db-01",
        hostname="db-01",
        ip_address="10.0.1.20",
        environment_id=env_cloud.id,
    )
    db_session.add_all([node_1, node_2])
    await db_session.commit()

    return {"cloud": env_cloud, "onprem": env_onprem}
