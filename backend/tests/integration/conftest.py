"""Private PostgreSQL cluster. Never use DATABASE_URL or TEST_DATABASE_URL for tests."""
import os
import secrets
import shutil
import socket
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import jwt
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import URL, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.api.dependencies import get_db
from app.core.config import settings
from app.main import app
from app.models.alert import AlertHistory
from app.models.enums import UserRoleEnum
from app.models.incident import Incident, IncidentAlert, IncidentEvent
from app.models.infrastructure import Container, Environment, Node, Service
from app.models.user import User
from app.services.node_telemetry import PrometheusClient


@pytest.fixture(scope="session")
def cluster():
    initdb = shutil.which("initdb")
    if not initdb:
        pytest.fail("Add the PostgreSQL 16 bin directory to PATH for integration tests.")
    pg_ctl = Path(initdb).with_name("pg_ctl.exe" if os.name == "nt" else "pg_ctl")
    password = secrets.token_urlsafe(32)
    with TemporaryDirectory(prefix="infrawatch_test_") as tmp:
        data = Path(tmp) / "data"
        pwfile = Path(tmp) / "pw"
        pwfile.write_text(password, encoding="ascii")
        subprocess.run(
            [initdb, "-D", data, "-U", "test_owner", "--auth=scram-sha-256",
             "--no-locale", "-E", "UTF8", f"--pwfile={pwfile}"], check=True,
        )
        pwfile.unlink()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        ctl = [pg_ctl, "-D", data, "-w"]
        subprocess.run([*ctl, "-l", Path(tmp) / "server.log", "-o",
                        f"-h 127.0.0.1 -p {port} -c unix_socket_directories=", "start"], check=True)
        try:
            yield URL.create("postgresql+asyncpg", "test_owner", password,
                             "127.0.0.1", port, "postgres"), data
        finally:
            subprocess.run([*ctl, "-m", "fast", "stop"], check=True)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_database(cluster):
    """Replace the parent migration fixture. Verify ownership before any DDL."""
    url, data = cluster
    engine = create_async_engine(url, poolclass=NullPool)

    def migrate(conn):
        config = Config(Path(__file__).resolve().parents[2] / "alembic.ini")
        config.attributes["connection"] = conn
        command.upgrade(config, "head")

    try:
        async with engine.begin() as conn:
            directory, port, db, user, empty = (await conn.exec_driver_sql("""
                SELECT current_setting('data_directory'), inet_server_port(),
                       current_database(), current_user,
                       NOT EXISTS (SELECT FROM pg_tables WHERE schemaname = 'public')
            """)).one()
            if not (Path(directory).samefile(data) and port == url.port
                    and db == url.database and user == url.username and empty):
                pytest.fail("Refusing to migrate an unverified test cluster")
            await conn.run_sync(migrate)
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def connection(setup_database):
    async with setup_database.connect() as conn:
        transaction = await conn.begin()
        try:
            yield conn
        finally:
            await transaction.rollback()
            for model in (
                Environment, Node, Container, Service, User, AlertHistory, Incident, IncidentAlert, IncidentEvent,
            ):
                assert await conn.scalar(select(model.id).limit(1)) is None


def session(conn):
    return AsyncSession(conn, expire_on_commit=False, join_transaction_mode="create_savepoint")


@pytest_asyncio.fixture
async def inventory(connection):
    a = Environment(name="A", type="ON_PREM")
    b = Environment(name="B", type="CLOUD")
    nodes = [
        Node(node_id=code, hostname=code, environment=env, ip_address=f"192.0.2.{i}")
        for i, (code, env) in enumerate([("a1", a), ("a2", a), ("b1", b)], 1)
    ]
    containers = [
        Container(node=node, name=node.hostname, runtime_id=uuid4().hex) for node in nodes
    ]
    services = [
        Service(name=name, environment=node.environment, description="original",
                nodes=[node], containers=[container])
        for name, node, container in zip(["svc-a1", "svc-a2", "svc-b1"], nodes, containers)
    ]
    owner, viewer = [
        User(username=role.value, full_name=role.value, email=f"{role.value}@example.test",
             password_hash=secrets.token_hex(32), role=role)
        for role in (UserRoleEnum.SERVICE_OWNER, UserRoleEnum.VIEWER)
    ]
    async with session(connection) as db:
        db.add_all([a, b, *nodes, *containers, *services, owner, viewer])
        await db.commit()
    return SimpleNamespace(a=a, b=b, nodes=nodes, containers=containers, services=services,
                           owner=owner, viewer=viewer, missing=str(uuid4()))


@pytest.fixture
def authorization(monkeypatch):
    key = secrets.token_hex(32)
    monkeypatch.setattr(settings, "AUTH_ENABLED", True)
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", SecretStr(key))

    def headers(user):
        claims = {"sub": str(user.id), "token_type": "access",
                  "exp": datetime.now(UTC) + timedelta(minutes=5)}
        return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="HS256")}

    return headers


@pytest_asyncio.fixture
async def client(connection, inventory, authorization, monkeypatch):
    async def override_db():
        async with session(connection) as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, override_db)
    monkeypatch.setattr(PrometheusClient, "query", AsyncMock(return_value=[]))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                           headers=authorization(inventory.owner)) as http:
        yield http
