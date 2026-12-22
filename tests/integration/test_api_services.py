import uuid
from typing import Any
import httpx
import pytest


SERVICES_PATH = "/api/v1/services"
ENVIRONMENTS_PATH = "/api/v1/environments"
NODES_PATH = "/api/v1/nodes"
CONTAINERS_PATH = "/api/v1/containers"

VALID_SERVICE_STATUSES = {"UP", "DOWN", "DEGRADED", "UNKNOWN"}
VALID_SERVICE_PROTOCOLS = {"HTTP", "HTTPS", "TCP", "GRPC"}


def _skip_if_unavailable(res: httpx.Response, endpoint_label: str) -> None:
    if res.status_code in (401, 403):
        pytest.skip(
            f"Blocked: {endpoint_label} yêu cầu xác thực/quyền (HTTP {res.status_code})."
        )
    if res.status_code in (404, 405, 501, 503):
        pytest.skip(
            f"Blocked: {endpoint_label} chưa sẵn sàng hoặc thiếu DB (HTTP {res.status_code})."
        )


def _assert_meta(body: dict[str, Any], *, expect_pagination: bool) -> dict[str, Any]:
    meta = body.get("meta")
    assert isinstance(meta, dict), f"Thiếu meta dict trong response: {body}"
    assert isinstance(meta.get("request_id"), str) and meta["request_id"].strip(), (
        f"Thiếu meta.request_id hợp lệ: {meta}"
    )
    if expect_pagination:
        pagination = meta.get("pagination")
        assert isinstance(pagination, dict), f"Thiếu meta.pagination: {meta}"
        for field in ("page", "page_size", "total_items", "total_pages"):
            assert isinstance(pagination.get(field), int), (
                f"pagination.{field} phải là int: {pagination}"
            )
    return meta


def _assert_error_response(
    res: httpx.Response,
    *,
    expected_status: int,
    expected_code: str | None = None,
) -> dict[str, Any]:
    assert res.status_code == expected_status, (
        f"Kỳ vọng HTTP {expected_status}, nhận {res.status_code}: {res.text}"
    )
    assert "Traceback" not in res.text, "Response lỗi không được để lộ stack trace"
    body = res.json()
    error = body.get("error")
    assert isinstance(error, dict), f"Response lỗi thiếu envelope 'error': {body}"
    assert isinstance(error.get("request_id"), str) and error["request_id"].strip()
    if expected_code is not None:
        assert error.get("code") == expected_code, (
            f"Kỳ vọng error.code='{expected_code}', nhận '{error.get('code')}': {body}"
        )
    return body


def _assert_service_item_shape(item: dict[str, Any]) -> None:
    for field in (
        "id",
        "environment_id",
        "name",
        "protocol",
        "endpoint_url",
        "is_monitored",
        "status",
        "open_alert_count",
        "created_at",
        "updated_at",
    ):
        assert field in item, f"ServiceItem thiếu trường '{field}': {item}"
    assert item["status"] in VALID_SERVICE_STATUSES, item
    assert item["protocol"] in VALID_SERVICE_PROTOCOLS, item
    assert item["open_alert_count"] is None or (
        isinstance(item["open_alert_count"], int) and item["open_alert_count"] >= 0
    ), item


@pytest.mark.api
def test_api_12_services_list_filters_and_validation(backend_client: httpx.Client):
    """API-012 / TC-API-06: Kiểm tra GET /api/v1/services, bộ lọc và validation lỗi 422."""
    res = backend_client.get(SERVICES_PATH, params={"page_size": 50})
    _skip_if_unavailable(res, f"GET {SERVICES_PATH}")
    assert res.status_code == 200, f"GET {SERVICES_PATH} thất bại ({res.status_code}): {res.text}"

    body = res.json()
    _assert_meta(body, expect_pagination=True)
    items = body.get("data")
    assert isinstance(items, list), body
    for item in items:
        _assert_service_item_shape(item)

    # Bộ lọc hợp lệ theo status, protocol, q, sort
    filtered = backend_client.get(
        SERVICES_PATH,
        params={"status": "UP,DOWN,UNKNOWN", "protocol": "HTTP", "sort": "-name,created_at"},
    )
    assert filtered.status_code == 200, filtered.text
    _assert_meta(filtered.json(), expect_pagination=True)
    for item in filtered.json().get("data", []):
        assert item["protocol"] == "HTTP"

    if items:
        env_id = items[0]["environment_id"]
        by_env = backend_client.get(SERVICES_PATH, params={"environment_id": env_id})
        assert by_env.status_code == 200, by_env.text
        for item in by_env.json().get("data", []):
            assert str(item["environment_id"]) == str(env_id)

        by_q = backend_client.get(SERVICES_PATH, params={"q": items[0]["name"]})
        assert by_q.status_code == 200, by_q.text
        assert any(item["id"] == items[0]["id"] for item in by_q.json().get("data", []))

    # Validation lỗi 422 cho query parameters
    for invalid_params in (
        {"sort": "invalid_column"},
        {"status": "NOT_A_STATUS"},
        {"protocol": "FTP"},
        {"environment_id": "not-a-uuid"},
        {"unknown_extra_param": "x"},
    ):
        bad_res = backend_client.get(SERVICES_PATH, params=invalid_params)
        _assert_error_response(bad_res, expected_status=422, expected_code="VALIDATION_ERROR")


@pytest.mark.api
def test_api_13_service_detail_and_not_found(backend_client: httpx.Client):
    """API-013 / TC-API-06: Kiểm tra GET /api/v1/services/{id} và 404 NOT_FOUND."""
    missing_res = backend_client.get(f"{SERVICES_PATH}/{uuid.uuid4()}")
    if missing_res.status_code in (401, 403, 501, 503):
        _skip_if_unavailable(missing_res, f"GET {SERVICES_PATH}/{{id}}")
    _assert_error_response(missing_res, expected_status=404, expected_code="NOT_FOUND")

    bad_uuid_res = backend_client.get(f"{SERVICES_PATH}/not-a-uuid")
    _assert_error_response(bad_uuid_res, expected_status=422, expected_code="VALIDATION_ERROR")

    list_res = backend_client.get(SERVICES_PATH, params={"page_size": 20})
    _skip_if_unavailable(list_res, f"GET {SERVICES_PATH}")
    assert list_res.status_code == 200
    items = list_res.json().get("data") or []
    if not items:
        pytest.skip("Blocked: DB chưa có bản ghi service seed để kiểm thử GET /api/v1/services/{id}.")

    service_id = items[0]["id"]
    detail_res = backend_client.get(f"{SERVICES_PATH}/{service_id}")
    assert detail_res.status_code == 200, detail_res.text
    detail_body = detail_res.json()
    _assert_meta(detail_body, expect_pagination=False)
    detail = detail_body.get("data")
    assert isinstance(detail, dict) and detail.get("id") == service_id, detail_body
    _assert_service_item_shape(detail)
    for collection_key in ("nodes", "containers", "alerts"):
        assert isinstance(detail.get(collection_key), list), (
            f"ServiceDetail.{collection_key} phải là list: {detail}"
        )


@pytest.mark.api
def test_api_14_15_service_create_conflict_patch_and_validation(
    backend_client: httpx.Client,
):
    """API-014 & API-015: Luồng POST -> 409 CONFLICT -> PATCH trên 01 bản ghi qa-e2e-svc-<hex8> cô lập."""
    envs_res = backend_client.get(ENVIRONMENTS_PATH, params={"page_size": 10})
    _skip_if_unavailable(envs_res, f"GET {ENVIRONMENTS_PATH}")
    envs = envs_res.json().get("data") or []
    if not envs:
        pytest.skip("Blocked: DB chưa có environment hợp lệ để tạo service kiểm thử API-014.")

    target_env_id = str(envs[0]["id"])
    unique_suffix = uuid.uuid4().hex[:8]
    unique_name = f"qa-e2e-svc-{unique_suffix}"

    # 1. Negative validation (422 extra="forbid", 422 missing environment_id, 422 short name, 404 PATCH)
    bad_extra = backend_client.post(
        SERVICES_PATH,
        json={
            "name": f"qa-bad-{unique_suffix}",
            "environment_id": target_env_id,
            "unexpected_field": "forbidden",
        },
    )
    if bad_extra.status_code in (401, 403, 404, 405, 501, 503):
        _skip_if_unavailable(bad_extra, f"POST {SERVICES_PATH}")
    _assert_error_response(bad_extra, expected_status=422, expected_code="VALIDATION_ERROR")

    bad_env = backend_client.post(
        SERVICES_PATH,
        json={"name": f"qa-badenv-{unique_suffix}", "environment_id": str(uuid.uuid4())},
    )
    _assert_error_response(bad_env, expected_status=422, expected_code="VALIDATION_ERROR")

    bad_short = backend_client.post(
        SERVICES_PATH,
        json={"name": "a", "environment_id": target_env_id},
    )
    _assert_error_response(bad_short, expected_status=422, expected_code="VALIDATION_ERROR")

    patch_missing = backend_client.patch(
        f"{SERVICES_PATH}/{uuid.uuid4()}",
        json={"description": "missing service"},
    )
    _assert_error_response(patch_missing, expected_status=404, expected_code="NOT_FOUND")

    # Lấy tối đa 1 node_id / container_id thực tế để kiểm chứng liên kết & gỡ liên kết trên PATCH
    nodes_res = backend_client.get(NODES_PATH, params={"page_size": 5})
    containers_res = backend_client.get(CONTAINERS_PATH, params={"page_size": 5})
    sample_node_ids = (
        [nodes_res.json()["data"][0]["id"]]
        if nodes_res.status_code == 200 and (nodes_res.json().get("data") or [])
        else []
    )
    sample_container_ids = (
        [containers_res.json()["data"][0]["id"]]
        if containers_res.status_code == 200 and (containers_res.json().get("data") or [])
        else []
    )

    created_id: str | None = None
    try:
        # 2. POST /api/v1/services -> 201 Created + Location header
        create_payload = {
            "name": unique_name,
            "environment_id": target_env_id,
            "description": "QA isolated E2E service record",
            "protocol": "HTTP",
            "endpoint_url": f"http://localhost:8001/qa/{unique_suffix}",
            "node_ids": sample_node_ids,
            "container_ids": sample_container_ids,
        }
        create_res = backend_client.post(SERVICES_PATH, json=create_payload)
        assert create_res.status_code == 201, (
            f"POST {SERVICES_PATH} thất bại ({create_res.status_code}): {create_res.text}"
        )
        create_body = create_res.json()
        _assert_meta(create_body, expect_pagination=False)
        created = create_body.get("data")
        assert isinstance(created, dict) and created.get("id"), create_body
        created_id = str(created["id"])

        location = create_res.headers.get("location", "")
        assert created_id in location and SERVICES_PATH in location, (
            f"Location header chưa khớp: {location}"
        )
        _assert_service_item_shape(created)
        assert created["name"] == unique_name
        assert str(created["environment_id"]) == target_env_id
        assert created["protocol"] == "HTTP"
        assert len(created.get("nodes", [])) == len(sample_node_ids)
        assert len(created.get("containers", [])) == len(sample_container_ids)

        # 3. Trùng name trong cùng environment_id -> 409 CONFLICT
        dup_res = backend_client.post(
            SERVICES_PATH,
            json={"name": unique_name, "environment_id": target_env_id},
        )
        _assert_error_response(dup_res, expected_status=409, expected_code="CONFLICT")

        # 4. PATCH /api/v1/services/{id} (API-015): cập nhật partial, giữ nguyên & gỡ liên kết
        patch_res = backend_client.patch(
            f"{SERVICES_PATH}/{created_id}",
            json={
                "description": f"QA patched {unique_suffix}",
                "protocol": "HTTPS",
                "endpoint_url": None,
                "node_ids": None,
                "container_ids": [],
            },
        )
        assert patch_res.status_code == 200, (
            f"PATCH {SERVICES_PATH}/{created_id} thất bại ({patch_res.status_code}): {patch_res.text}"
        )
        patch_body = patch_res.json()
        _assert_meta(patch_body, expect_pagination=False)
        patched = patch_body["data"]
        assert patched["name"] == unique_name
        assert patched["description"] == f"QA patched {unique_suffix}"
        assert patched["protocol"] == "HTTPS"
        assert patched["endpoint_url"] is None
        assert len(patched.get("nodes", [])) == len(sample_node_ids)
        assert patched.get("containers", []) == []

        # PATCH vi phạm extra="forbid" -> 422 VALIDATION_ERROR
        bad_patch = backend_client.patch(
            f"{SERVICES_PATH}/{created_id}",
            json={"unexpected_field": True},
        )
        _assert_error_response(bad_patch, expected_status=422, expected_code="VALIDATION_ERROR")
    finally:
        if created_id is not None:
            # Gọi DELETE nếu sau này M05 bổ sung; bỏ qua an toàn 404/405 nếu chưa mở
            del_res = backend_client.delete(f"{SERVICES_PATH}/{created_id}")
            if del_res.status_code not in (200, 204, 404, 405, 501):
                raise AssertionError(
                    f"DELETE {SERVICES_PATH}/{created_id} thất bại ({del_res.status_code}): {del_res.text}"
                )
