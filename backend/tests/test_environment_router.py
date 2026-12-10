from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
import pytest_asyncio
from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient

from app.api.dependencies import get_db
from app.api.v1.endpoints.environments import router
from app.schemas.enums import EnvironmentType

# 1. Khởi tạo app test độc lập và gắn middleware tạo request_id
app = FastAPI()


@app.middleware("http")
async def add_test_request_id(request: Request, call_next):
    request.state.request_id = "00000000-0000-4000-8000-000000000001"
    return await call_next(request)


app.include_router(router, prefix="/api/v1/environments")


# Mock get_db để không kết nối DB thật
async def override_get_db():
    yield MagicMock()


app.dependency_overrides[get_db] = override_get_db

# Dữ liệu mẫu chuẩn cho EnvironmentSummary & EnvironmentDetail
SAMPLE_ID = uuid4()
SAMPLE_ENV_SUMMARY = {
    "id": str(SAMPLE_ID),
    "name": "prod-aws-ap-southeast-1",
    "type": "CLOUD",
    "description": "Production AWS Singapore",
    "node_counts": {"total": 5, "healthy": 5, "unhealthy": 0},
    "created_at": datetime.now(timezone.utc).isoformat(),
    "updated_at": datetime.now(timezone.utc).isoformat(),
}

SAMPLE_ENV_DETAIL = {
    **SAMPLE_ENV_SUMMARY,
    "metadata": {"region": "ap-southeast-1", "tier": "critical"},
    "nodes": [],
    "services": [],
}


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


# =====================================================================
# TEST API-001: GET /api/v1/environments
# =====================================================================
@pytest.mark.asyncio
async def test_list_environments_success(client: AsyncClient):
    with patch(
        "app.services.environment_service.get_environments",
        new_callable=AsyncMock,
    ) as mock_get_envs:
        # Giả lập service trả về 1 item, total_items = 25, có 1 warning từ Prometheus
        mock_get_envs.return_value = (
            [SAMPLE_ENV_SUMMARY],
            25,
            [
                {
                    "code": "PROMETHEUS_TIMEOUT",
                    "message": "Prometheus timeout: hiển thị node_counts mặc định",
                }
            ],
        )

        response = await client.get(
            "/api/v1/environments",
            params={"page": 2, "page_size": 10, "type": "CLOUD", "q": "prod", "sort": "-name,created_at"},
        )

        assert response.status_code == 200
        body = response.json()
        assert len(body["data"]) == 1
        assert body["data"][0]["name"] == "prod-aws-ap-southeast-1"
        assert body["meta"]["request_id"] == "00000000-0000-4000-8000-000000000001"
        assert body["meta"]["pagination"] == {
            "page": 2,
            "page_size": 10,
            "total_items": 25,
            "total_pages": 3,  # ceil(25 / 10) = 3
        }
        assert len(body["meta"]["warnings"]) == 1


@pytest.mark.asyncio
async def test_list_environments_invalid_sort_returns_422(client: AsyncClient):
    response = await client.get("/api/v1/environments", params={"sort": "name,hacked_column"})

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "VALIDATION_ERROR"
    assert detail["details"][0]["field"] == "sort"


@pytest.mark.asyncio
async def test_list_environments_invalid_pagination_returns_422(client: AsyncClient):
    # page_size > 100 vi phạm Query(le=100)
    response = await client.get("/api/v1/environments", params={"page": 0, "page_size": 150})
    assert response.status_code == 422


# =====================================================================
# TEST API-002: GET /api/v1/environments/{id}
# =====================================================================
@pytest.mark.asyncio
async def test_get_environment_detail_success(client: AsyncClient):
    with patch(
        "app.services.environment_service.get_environment_by_id",
        new_callable=AsyncMock,
    ) as mock_get_by_id:
        mock_get_by_id.return_value = (SAMPLE_ENV_DETAIL, None)

        response = await client.get(f"/api/v1/environments/{SAMPLE_ID}")

        assert response.status_code == 200
        body = response.json()
        assert body["data"]["id"] == str(SAMPLE_ID)
        assert body["data"]["metadata"]["region"] == "ap-southeast-1"
        assert body["meta"]["warnings"] is None


@pytest.mark.asyncio
async def test_get_environment_detail_not_found_404(client: AsyncClient):
    missing_id = uuid4()
    with patch(
        "app.services.environment_service.get_environment_by_id",
        new_callable=AsyncMock,
    ) as mock_get_by_id:
        mock_get_by_id.return_value = (None, None)

        response = await client.get(f"/api/v1/environments/{missing_id}")

        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "NOT_FOUND"


# =====================================================================
# TEST API-003: PATCH /api/v1/environments/{id}
# =====================================================================
@pytest.mark.asyncio
async def test_update_environment_partial_success(client: AsyncClient):
    updated_mock = {**SAMPLE_ENV_DETAIL, "description": "Updated description"}

    with patch(
        "app.services.environment_service.update_environment",
        new_callable=AsyncMock,
    ) as mock_update:
        mock_update.return_value = (updated_mock, None)

        # Chỉ gửi description, không gửi name/metadata để test exclude_unset=True
        response = await client.patch(
            f"/api/v1/environments/{SAMPLE_ID}",
            json={"description": "Updated description"},
        )

        assert response.status_code == 200
        assert response.json()["data"]["description"] == "Updated description"

        # Xác nhận service chỉ nhận đúng trường description (không bị chèn None vào các trường khác)
        called_kwargs = mock_update.call_args.kwargs
        assert called_kwargs["update_data"] == {"description": "Updated description"}
