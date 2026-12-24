import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import settings
from app.models.alert import AlertHistory
from app.models.enums import AlertStateEnum, SeverityEnum
from app.models.infrastructure import Node, Service
from app.schemas.alert import AlertHistoryListResponse, AlertmanagerWebhookAlert
from app.services.alert_history_service import record_alerts

FP = "a1b2c3d4e5f67890"
START = datetime(2026, 12, 23, 2, tzinfo=UTC)
END = START + timedelta(minutes=15)
HISTORY_URL = f"{settings.API_V1_STR}/alerts/history"


def firing_alert(fingerprint=FP):
    return {
        "fingerprint": fingerprint,
        "status": "firing",
        "labels": {"alertname": "HighNodeCPU", "severity": "warning", "instance": "aws-web-01:9100"},
        "annotations": {"summary": "CPU high", "description": "CPU above 90%", "runbook": "cpu"},
        "startsAt": START.isoformat(),
        "endsAt": "0001-01-01T00:00:00Z",
    }


async def test_webhook_updates_the_same_occurrence(client, db_session, seed_environments, monkeypatch):
    monkeypatch.setattr(settings, "ALERTMANAGER_WEBHOOK_TOKEN", SecretStr("history-test"))
    node = await db_session.scalar(select(Node).where(Node.node_id == "aws-web-01"))
    service = Service(name="web", environment_id=node.environment_id, nodes=[node])
    db_session.add(service)
    await db_session.flush()

    async def deliver(*alerts):
        response = await client.post(
            f"{settings.API_V1_STR}/webhooks/alertmanager",
            headers={"X-Webhook-Token": "history-test"}, json={"alerts": alerts},
        )
        assert response.status_code == 200, response.text
        assert response.json() == {"status": "accepted", "processed": len(alerts)}

    history = (
        select(AlertHistory).where(AlertHistory.fingerprint == FP)
        .order_by(AlertHistory.starts_at).execution_options(populate_existing=True)
    )
    firing = firing_alert()
    await deliver(firing, firing)
    row = (await db_session.scalars(history)).one()
    original_id, created_at = row.id, row.created_at
    assert original_id is not None
    assert row.alertname == "HighNodeCPU" and row.severity is SeverityEnum.WARNING
    assert row.status is AlertStateEnum.FIRING and row.starts_at == START and row.ends_at is None
    assert row.instance == "aws-web-01:9100" and row.summary == "CPU high" and row.description == "CPU above 90%"
    assert row.labels == firing["labels"] and row.annotations == firing["annotations"]
    assert (row.environment_id, row.node_id, row.service_id) == (seed_environments["cloud"].id, node.id, service.id)

    resolved = {
        **firing, "status": "resolved", "startsAt": "2026-12-23T09:00:00+07:00", "endsAt": END.isoformat(),
        "annotations": {"summary": "Recovered"},
    }
    await deliver(resolved)
    row = (await db_session.scalars(history)).one()
    assert (row.id, row.created_at, row.starts_at) == (original_id, created_at, START)
    assert row.status is AlertStateEnum.RESOLVED and row.ends_at == END
    assert row.summary == "CPU high" and row.annotations == firing["annotations"]

    await deliver(resolved, firing)
    row = (await db_session.scalars(history)).one()
    assert (row.id, row.status, row.ends_at) == (original_id, AlertStateEnum.RESOLVED, END)

    next_start = START + timedelta(hours=1)
    await deliver({**firing, "startsAt": next_start.isoformat()})
    previous, current = (await db_session.scalars(history)).all()
    assert previous.id == original_id and previous.ends_at == END
    assert current.id != original_id and current.starts_at == next_start
    assert current.status is AlertStateEnum.FIRING and current.ends_at is None

    response = await client.get(HISTORY_URL, params={"fingerprint": FP})
    assert response.status_code == 200, response.text
    page = AlertHistoryListResponse.model_validate(response.json())
    assert [item.id for item in page.data] == [current.id, original_id]
    assert page.data[0].ends_at is None and page.data[1].ends_at == END
    assert page.data[1].labels == firing["labels"] and page.data[1].service_id == service.id


async def test_resolution_before_firing_with_unknown_inventory(db_session):
    firing = firing_alert()
    resolved = {**firing, "status": "resolved", "endsAt": END.isoformat()}
    for payload in (resolved, firing):
        await record_alerts(db_session, [AlertmanagerWebhookAlert.model_validate(payload)])
    row = (await db_session.scalars(select(AlertHistory).where(AlertHistory.fingerprint == FP))).one()
    assert row.status is AlertStateEnum.RESOLVED and row.ends_at == END
    assert row.environment_id is row.node_id is row.service_id is None


async def test_concurrent_webhooks_share_one_occurrence(db_session):
    # Each request needs its own transaction in the disposable PostgreSQL test schema.
    sessions = async_sessionmaker(db_session.bind.engine)
    fingerprint = uuid4().hex[:16]
    firing = firing_alert(fingerprint)
    resolved = {**firing, "status": "resolved", "endsAt": END.isoformat()}
    barrier = asyncio.Barrier(4)

    async def deliver(payload):
        async with sessions() as session:
            await session.connection()
            await barrier.wait()
            await record_alerts(session, [AlertmanagerWebhookAlert.model_validate(payload)])

    try:
        async with asyncio.TaskGroup() as group:
            for payload in (firing, resolved, firing, resolved):
                group.create_task(deliver(payload))
        row = (await db_session.scalars(select(AlertHistory).where(AlertHistory.fingerprint == fingerprint))).one()
        assert row.status is AlertStateEnum.RESOLVED
        assert (row.starts_at, row.ends_at) == (START, END)
    finally:
        async with sessions.begin() as session:
            await session.execute(delete(AlertHistory).where(AlertHistory.fingerprint == fingerprint))


@pytest.fixture
async def history_rows(db_session, seed_environments):
    cloud, dc = seed_environments["cloud"], seed_environments["onprem"]
    node = await db_session.scalar(select(Node).where(Node.node_id == "aws-web-01"))
    rows = [
        AlertHistory(
            id=UUID(int=number), fingerprint=FP if number == 1 else f"{number:016x}",
            environment_id=env.id, node_id=node.id if number == 1 else None,
            alertname=name, severity=severity, summary=summary, instance="instance-only",
            status="RESOLVED" if end is not None else "FIRING",
            starts_at=START + timedelta(minutes=start),
            ends_at=START + timedelta(minutes=end) if end is not None else None,
        )
        for number, env, name, severity, summary, start, end in [
            (1, cloud, "HighNodeCPU", "WARNING", "CPU above 90%", 0, 15),
            (2, dc, "NodeDown", "CRITICAL", "Host offline", 5, None),
            (3, cloud, "DiskSpace", "INFO", "Disk_space low", 10, 12),
            (4, dc, "HighNodeCPU", "CRITICAL", "CPU high", 10, None),
        ]
    ]
    db_session.add_all(rows)
    await db_session.flush()
    return rows


async def history_page(client, **params):
    response = await client.get(HISTORY_URL, params=params)
    assert response.status_code == 200, response.text
    page = AlertHistoryListResponse.model_validate(response.json())
    assert page.meta.request_id == response.headers["X-Request-ID"]
    return [item.id.int for item in page.data], page.meta.pagination


async def test_history_filters_and_time_boundaries(client, history_rows):
    first, second, *_ = history_rows
    filters = [
        ({"status": "RESOLVED"}, [3, 1]),
        ({"fingerprint": FP}, [1]),
        ({"severity": "WARNING", "q": "HighNodeCPU"}, [1]),
        ({"q": "  highnodecpu "}, [4, 1]),
        ({"q": "OFFLINE"}, [2]),
        ({"q": "instance-only"}, []),
        ({"q": "%"}, [1]),
        ({"q": "_"}, [3]),
        ({"environment_id": first.environment_id}, [3, 1]),
        ({"node_id": first.node_id}, [1]),
        ({"environment_id": second.environment_id, "node_id": first.node_id}, []),
        ({"severity": "INFO,WARNING", "fingerprint": f"{FP},{second.fingerprint}"}, [1]),
        ({"from": "2026-12-23T09:05:00+07:00", "to": "2026-12-23T02:10:00Z"}, [2]),
        ({"from": "2026-12-23T02:10:00Z"}, [3, 4]),
        ({"to": "2026-12-23T02:05:00Z"}, [1]),
    ]
    for params, expected in filters:
        ids, pagination = await history_page(client, **params)
        assert ids == expected, params
        assert pagination.total_items == len(expected)
        assert pagination.total_pages == (1 if expected else 0)


async def test_history_sort_and_pagination(client, history_rows):
    ids, pagination = await history_page(client)
    assert ids == [3, 4, 2, 1]
    assert pagination.model_dump() == {"page": 1, "page_size": 20, "total_items": 4, "total_pages": 1}
    for sort, expected in [
        ("starts_at", [1, 2, 3, 4]),
        ("-severity,-starts_at", [4, 2, 1, 3]),
        ("severity", [3, 1, 2, 4]),
        ("ends_at", [3, 1, 2, 4]),
        ("-ends_at", [1, 3, 2, 4]),
    ]:
        ids, _ = await history_page(client, sort=sort)
        assert ids == expected, sort
    for page, expected in enumerate(([3], [4], [2], []), start=1):
        ids, pagination = await history_page(client, page=page, page_size=1, **{"from": "2026-12-23T02:05:00Z"})
        assert ids == expected
        assert pagination.model_dump() == {"page": page, "page_size": 1, "total_items": 3, "total_pages": 3}
