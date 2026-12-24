from secrets import compare_digest
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.security import APIKeyHeader
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db
from app.core.config import settings
from app.core.exceptions import AppUnauthorizedError
from app.schemas.alert import AlertmanagerWebhookPayload, WebhookResponse
from app.schemas.common import ErrorResponse
from app.services.alert_history_service import record_alerts

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])
webhook_token = APIKeyHeader(name="X-Webhook-Token", scheme_name="AlertmanagerWebhookToken", auto_error=False)


async def verify_webhook_token(token: Annotated[str | None, Depends(webhook_token)]) -> None:
    secret = settings.ALERTMANAGER_WEBHOOK_TOKEN
    expected = secret.get_secret_value() if secret else ""
    if not expected.strip() or not token or not compare_digest(token.encode(), expected.encode()):
        raise AppUnauthorizedError("Thiếu X-Webhook-Token hoặc token không hợp lệ.")


@router.post(
    "/alertmanager",
    summary="API-026 · Nhận cảnh báo từ Alertmanager",
    dependencies=[Depends(verify_webhook_token)],
    responses={401: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
async def ingest_alertmanager(
    payload: AlertmanagerWebhookPayload,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> WebhookResponse:
    processed = await record_alerts(db, payload.alerts)
    return WebhookResponse(processed=processed)
