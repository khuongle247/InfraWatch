from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.infrastructure import Container, Node, Service


@pytest.fixture(scope="session")
def setup_database():
    """Override the parent fixture so unit tests never run PostgreSQL migrations."""


@pytest.fixture
def db():
    session = AsyncMock(spec=AsyncSession)
    session.scalars.return_value = Mock(all=Mock(return_value=[]))
    return session


@pytest.fixture
def nodes():
    environment_id = uuid4()
    return [
        Node(id=uuid4(), environment_id=environment_id, node_id=code, hostname=code)
        for code in ("host-a", "host-b")
    ]


@pytest.fixture
def containers(nodes):
    now = datetime.now(UTC)
    return [
        Container(id=uuid4(), node_id=node.id, name=node.hostname + "-api",
                  runtime_id="runtime", created_at=now, updated_at=now)
        for node in nodes
    ]


@pytest.fixture
def service(nodes, containers):
    now = datetime.now(UTC)
    return Service(
        id=uuid4(), name="billing", environment_id=nodes[0].environment_id,
        protocol="HTTPS", endpoint_url="https://billing.test", description="Original",
        is_monitored=True, created_at=now, updated_at=now,
        nodes=nodes[:1], containers=containers[:1],
    )
