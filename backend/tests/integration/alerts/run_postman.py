"""Opt-in live HTTP tests. Run explicitly with pytest, using tests/conftest.py's disposable schema."""
import asyncio
import json
import os
import secrets
import socket
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import uvicorn
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.api.dependencies import get_db
from app.core.config import settings
from app.main import app

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
TOOLS = ROOT / "tmp/alert-history"
OUT = ROOT / "evidence/test-results" / f"{datetime.now():%Y-%m-%d}-alert-history"
COLLECTION = HERE / "InfraWatch.postman_collection.json"
SQL = (HERE / "check_history.sql").read_text(encoding="utf-8")
FP = "a1b2c3d4e5f67890"


def save(name, data):
    def serialize(value):
        if isinstance(value, timedelta):
            return str(value).zfill(8)
        if isinstance(value, datetime):
            return value.isoformat()
        return str(value)

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(data, default=serialize, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_folder(folder, base, token, original_id):
    options = {"folder": folder, "baseUrl": base, "webhookToken": token, "occurrenceId": original_id}
    result = subprocess.run(
        ["node", str(HERE / "run_folder.cjs"), str(COLLECTION)],
        input=json.dumps(options), capture_output=True, text=True, encoding="utf-8",
        env={**os.environ, "NODE_PATH": str(TOOLS / "node_modules")}, timeout=150,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.replace(token, "[redacted]"))
    report = json.loads(result.stdout)
    save(folder + ".json", report)
    assert report["failures"] == []
    expected = {"01-firing": 1, "02-retry": 3, "03-resolve": 1, "04-verify": 11}
    assert report["requests"] == report["assertions"] == len(report["responses"]) == expected[folder]
    print(folder, report["assertions"], "PASS", flush=True)
    return report["responses"]


async def snapshot(engine, name, status, original_id=None):
    async with engine.connect() as conn:
        rows = [dict(row) for row in (await conn.execute(text(SQL))).mappings()]
    save(name + ".json", rows)
    row, = rows
    assert row["status"] == status and row["severity"] == "WARNING" and row["alertname"] == "HighNodeCPU"
    if original_id:
        assert str(row["id"]) == original_id
    if status == "FIRING":
        assert row["ends_at"] is None and row["duration"] is None
    else:
        assert row["duration"] == timedelta(minutes=15)
    return row


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
async def live_backend(db_session, monkeypatch):
    # Use the same migrated test schema, with independent transactions for each request and SQL check.
    engine = db_session.bind.engine
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def get_test_db():
        async with sessions() as session:
            yield session

    token = secrets.token_hex(32)
    monkeypatch.setattr(settings, "ALERTMANAGER_WEBHOOK_TOKEN", SecretStr(token))
    monkeypatch.setattr(settings, "AUTH_ENABLED", False)
    monkeypatch.setitem(app.dependency_overrides, get_db, get_test_db)
    port = free_port()
    base = f"http://127.0.0.1:{port}{settings.API_V1_STR}"
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="off"))
    task = asyncio.create_task(server.serve())
    try:
        async with asyncio.timeout(30):
            while not server.started:
                if task.done():
                    await task
                    raise RuntimeError("Uvicorn did not start")
                await asyncio.sleep(0.1)
        yield base, token
    finally:
        server.should_exit = True
        await task


async def test_postman_lifecycle(live_backend, db_session):
    base, token = live_backend
    engine = db_session.bind.engine
    collection = json.loads(COLLECTION.read_text(encoding="utf-8"))
    for index, filename in [(0, "firing.json"), (2, "resolved.json")]:
        body = collection["item"][index]["item"][0]["request"]["body"]["raw"]
        assert json.loads(body) == json.loads((HERE / filename).read_text(encoding="utf-8"))

    await asyncio.to_thread(run_folder, "01-firing", base, token, "")
    first = await snapshot(engine, "02-db-firing", "FIRING")
    uid = str(first["id"])
    retry = await asyncio.to_thread(run_folder, "02-retry", base, token, uid)
    assert retry[0]["body"]["data"][0]["id"] == uid
    await snapshot(engine, "04-db-retry", "FIRING", uid)
    await asyncio.to_thread(run_folder, "03-resolve", base, token, uid)
    await snapshot(engine, "06-db-resolved", "RESOLVED", uid)
    final = await asyncio.to_thread(run_folder, "04-verify", base, token, uid)
    assert final[0]["body"]["data"][0]["id"] == uid
    last = await snapshot(engine, "08-db-final", "RESOLVED", uid)
    save("lifecycle.json", {"fingerprint": FP, "id": uid, "duration": last["duration"],
                            "database": engine.url.database, "schema": db_session.info["schema"],
                            "finished_utc": datetime.now(UTC), "result": "PASS"})


async def test_real_alertmanager(live_backend, tmp_path):
    base, token = live_backend
    binary = Path(os.environ.get("ALERTMANAGER_BIN", TOOLS / "alertmanager-0.28.1.windows-amd64/alertmanager.exe"))
    if not binary.is_file():
        pytest.skip("Set ALERTMANAGER_BIN to a local Alertmanager executable for the live sender test.")
    port = free_port()
    address = f"127.0.0.1:{port}"
    am = f"http://{address}"
    config = tmp_path / "alertmanager.yml"
    # The isolated sender has a single loopback receiver. No shared notification channels.
    config.write_text(f"""route:
  receiver: backend
  group_wait: 1s
  group_interval: 1s
  repeat_interval: 1h
receivers:
  - name: backend
    webhook_configs:
      - url: {base}/webhooks/alertmanager
        send_resolved: true
        http_config:
          http_headers:
            X-Webhook-Token:
              secrets: ['{token}']
""", encoding="utf-8")
    args = [str(binary), f"--config.file={config}", f"--storage.path={tmp_path / 'storage'}",
            f"--web.listen-address={address}", "--cluster.listen-address="]
    process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=10) as client:
            async with asyncio.timeout(40):
                while True:
                    if process.poll() is not None:
                        raise RuntimeError(process.stderr.read().decode().replace(token, "[redacted]"))
                    try:
                        if (await client.get(am + "/-/ready")).is_success:
                            break
                    except httpx.ConnectError:
                        pass
                    await asyncio.sleep(0.5)
            version = (await client.get(am + "/api/v2/status")).json()["versionInfo"]["version"]
            started = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=2)
            events = []
            for status in ("FIRING", "RESOLVED"):
                stop = datetime.now(UTC).replace(microsecond=0)
                if status == "FIRING":
                    stop += timedelta(minutes=5)
                event = {
                    "labels": {"alertname": "InfraWatchLiveTest", "instance": "local-test:9100", "severity": "warning"},
                    "annotations": {"summary": "Isolated Alertmanager webhook"},
                    "startsAt": started.isoformat(), "endsAt": stop.isoformat(),
                }
                sent = await client.post(am + "/api/v2/alerts", json=[event])
                sent.raise_for_status()
                async with asyncio.timeout(45):
                    while True:
                        response = await client.get(base + "/alerts/history", params={"q": "InfraWatchLiveTest"})
                        response.raise_for_status()
                        rows = response.json()["data"]
                        if rows and rows[0]["status"] == status:
                            break
                        await asyncio.sleep(1)
                row, = rows
                assert datetime.fromisoformat(row["starts_at"]) == started
                if status == "FIRING":
                    assert row["ends_at"] is None
                else:
                    assert row["id"] == events[0]["history"]["id"]
                    assert datetime.fromisoformat(row["ends_at"]) == stop
                events.append({"sent_to_alertmanager": event, "http": sent.status_code,
                               "api_025_http": response.status_code, "history": row})
            save("alertmanager.json", {"version": version, "result": "PASS", "events": events})
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=15)
        config.unlink(missing_ok=True)
