from secrets import compare_digest
from typing import Annotated

from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db
from app.core.config import settings
from app.core.exceptions import AppUnauthorizedError
from app.services.alert_history_service import AlertmanagerWebhookPayload, record_alerts

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


@router.post("/alertmanager")
async def ingest_alertmanager(
    payload: AlertmanagerWebhookPayload,
    db: Annotated[AsyncSession, Depends(get_db)],
    token: Annotated[str | None, Header(alias="X-Webhook-Token")] = None,
    authorization: Annotated[str | None, Header()] = None,
):
    if token is None and authorization:
        scheme, _, credentials = authorization.partition(" ")
        if scheme.lower() == "bearer":
            token = credentials
    secret = settings.ALERTMANAGER_WEBHOOK_TOKEN
    expected = secret.get_secret_value() if secret else ""
    if not expected or not token or not compare_digest(token.encode(), expected.encode()):
        raise AppUnauthorizedError()
    await record_alerts(db, payload.alerts)
    return {"status": "accepted", "processed": len(payload.alerts)}
