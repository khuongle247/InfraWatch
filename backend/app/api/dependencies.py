
from collections.abc import AsyncIterator, Iterator
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import AppUnauthorizedError
from app.db.session import AsyncSessionLocal, sync_session_factory
from app.integrations.prometheus.client import PrometheusClient
from app.models.user import User
from app.services.container_service import ContainerService
from app.services.node_service import NodeService
from app.services.service_service import ServiceInventory


async def get_db() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionLocal() as db:
        yield db


def get_sync_db() -> Iterator[Session]:
    sessions = sync_session_factory()
    with sessions() as db:
        yield db


def get_request_id(request: Request) -> str:
    return request.state.request_id


def get_prometheus_client() -> PrometheusClient:
    return PrometheusClient()


def get_node_service(
    db: Annotated[Session | AsyncSession, Depends(get_db)],
    prometheus: Annotated[PrometheusClient, Depends(get_prometheus_client)],
) -> NodeService:
    return NodeService(db, prometheus)


def get_container_service(
    db: Annotated[Session | AsyncSession, Depends(get_db)],
    prometheus: Annotated[PrometheusClient, Depends(get_prometheus_client)],
) -> ContainerService:
    return ContainerService(db, prometheus)


def get_service_inventory(
    db: Annotated[Session | AsyncSession, Depends(get_db)],
    prometheus: Annotated[PrometheusClient, Depends(get_prometheus_client)],
) -> ServiceInventory:
    return ServiceInventory(db, prometheus)


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))],
    inventory: Annotated[NodeService, Depends(get_node_service)],
) -> User | None:
    if not settings.AUTH_ENABLED:
        return None
    if credentials is None or not settings.JWT_SECRET_KEY:
        raise AppUnauthorizedError()
    try:
        claims = jwt.decode(
            credentials.credentials,
            settings.JWT_SECRET_KEY.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["sub", "exp"]},
        )
        user_id = UUID(claims["sub"])
    except (jwt.InvalidTokenError, ValueError, TypeError) as exc:
        raise AppUnauthorizedError() from exc
    if claims.get("token_type") != "access":
        raise AppUnauthorizedError()
    users = await inventory.select_all(select(User).where(User.id == user_id, User.is_active.is_(True)))
    if not users:
        raise AppUnauthorizedError()
    return users[0]
