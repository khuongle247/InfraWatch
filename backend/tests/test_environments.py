import time
import uuid
import httpx
import pytest
import respx
from app.core.config import settings

pytestmark = pytest.mark.asyncio


@respx.mock
async def test_list_environments_success_with_prometheus(client, seed_environments):
    """Test API-001: Lấy danh sách thành công + tính đúng node_counts từ Prometheus."""
    now_ts = time.time()
    # Mock phản hồi từ Prometheus: aws-web-01 UP (1), aws-db-01 DOWN (0)
    respx.get(f"{settings.PROMETHEUS_URL}/api/v1/query").mock(
        return_value=httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "resultType": "matrix",
                    "result": [
                        {"metric": {"node_id": "aws-web-01"}, "values": [[now_ts, "1"]]},
                        {"metric": {"node_id": "aws-db-01"}, "values": [[now_ts, "0"]]},
                    ]
                },
            },
        )
    )

    response = await client.get("/api/v1/environments?type=CLOUD&q=AWS")
    assert response.status_code == 200

    body = response.json()
    assert body["meta"]["pagination"]["total_items"] == 1
    assert body["meta"].get("warnings") is None

    env_item = body["data"][0]
    assert env_item["name"] == "AWS Production"
    assert env_item["node_counts"] == {"total": 2, "up": 1, "down": 1, "unknown": 0}


@respx.mock
async def test_list_environments_degraded_mode(client, seed_environments):
    """Test API-001 (Mục 2.3): Prometheus sập -> Vẫn trả 200, node_counts = UNKNOWN và có warnings."""
    respx.get(f"{settings.PROMETHEUS_URL}/api/v1/query").mock(
        side_effect=httpx.ConnectTimeout("Connection timeout")
    )

    response = await client.get("/api/v1/environments?type=CLOUD")
    assert response.status_code == 200

    body = response.json()
    env_item = body["data"][0]
    assert env_item["node_counts"] == {"total": 2, "up": 0, "down": 0, "unknown": 2}
    assert body["meta"]["warnings"][0]["code"] == "PROMETHEUS_UNAVAILABLE"


async def test_list_environments_invalid_sort_422(client):
    """Test API-001 (Mục 2.4): Truyền sort ngoài whitelist trả về 422 VALIDATION_ERROR."""
    response = await client.get("/api/v1/environments?sort=unknown_column")
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"


@respx.mock
async def test_get_environment_detail_and_404(client, seed_environments):
    """Test API-002: Xem chi tiết môi trường và trường hợp không tồn tại (404)."""
    respx.get(f"{settings.PROMETHEUS_URL}/api/v1/query").mock(
        return_value=httpx.Response(200, json={"status": "success", "data": {"resultType": "matrix", "result": []}})
    )

    env_id = seed_environments["onprem"].id
    res_ok = await client.get(f"/api/v1/environments/{env_id}")
    assert res_ok.status_code == 200
    assert res_ok.json()["data"]["metadata"] == {"dc": "DC-HCM-01"}

    # Test ID không tồn tại -> 404 NOT_FOUND
    res_404 = await client.get(f"/api/v1/environments/{uuid.uuid4()}")
    assert res_404.status_code == 404
    assert res_404.json()["error"]["code"] == "NOT_FOUND"


@respx.mock
async def test_update_environment_and_conflict_409(client, seed_environments):
    """Test API-003: Cập nhật môi trường thành công và lỗi trùng tên 409 CONFLICT."""
    respx.get(f"{settings.PROMETHEUS_URL}/api/v1/query").mock(
        return_value=httpx.Response(200, json={"status": "success", "data": {"resultType": "matrix", "result": []}})
    )

    cloud_env = seed_environments["cloud"]
    onprem_env = seed_environments["onprem"]

    # 1. Cập nhật thành công
    res_ok = await client.patch(
        f"/api/v1/environments/{cloud_env.id}",
        json={"description": "Mô tả đã cập nhật", "metadata": {"region": "ap-southeast-1", "tier": "prod"}},
    )
    assert res_ok.status_code == 200
    assert res_ok.json()["data"]["description"] == "Mô tả đã cập nhật"

    # 2. Đổi tên trùng với môi trường khác -> 409 CONFLICT
    res_409 = await client.patch(
        f"/api/v1/environments/{cloud_env.id}",
        json={"name": onprem_env.name},
    )
    assert res_409.status_code == 409
    assert res_409.json()["error"]["code"] == "CONFLICT"
