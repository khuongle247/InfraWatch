import uuid
from typing import Any
import httpx
import pytest


ENVIRONMENTS_PATH = "/api/v1/environments"


def _short_id() -> str:
    return uuid.uuid4().hex[:8]


def _assert_valid_meta(meta: dict[str, Any], *, expect_pagination: bool) -> None:
    assert isinstance(meta, dict), f"meta phải là dict, nhận được: {type(meta)}"
    assert isinstance(meta.get("request_id"), str) and meta["request_id"].strip(), (
        f"Thiếu meta.request_id hợp lệ: {meta}"
    )
    if expect_pagination:
        pagination = meta.get("pagination")
        assert isinstance(pagination, dict), f"Thiếu meta.pagination: {meta}"
        for field in ("page", "page_size", "total_items", "total_pages"):
            assert isinstance(pagination.get(field), int), (
                f"Trường pagination.{field} phải là int: {pagination}"
            )
    warnings = meta.get("warnings")
    if warnings is not None:
        assert isinstance(warnings, list), f"meta.warnings phải là list hoặc None: {warnings}"


def _assert_environment_summary(item: dict[str, Any], *, expected_type: str | None = None) -> None:
    for field in ("id", "name", "type", "node_counts", "created_at", "updated_at"):
        assert field in item, f"Thiếu trường '{field}' trong EnvironmentSummary: {item}"

    assert item["type"] in {"CLOUD", "ON_PREM"}, f"Giá trị type không hợp lệ: {item['type']}"
    if expected_type is not None:
        assert item["type"] == expected_type, (
            f"Kỳ vọng type={expected_type} nhưng nhận {item['type']} cho {item.get('name')}"
        )

    node_counts = item["node_counts"]
    assert isinstance(node_counts, dict), f"node_counts phải là dict: {node_counts}"
    for key in ("total", "up", "down", "unknown"):
        assert isinstance(node_counts.get(key), int) and node_counts[key] >= 0, (
            f"node_counts.{key} phải là int >= 0: {node_counts}"
        )


def _assert_error_envelope(
    resp: httpx.Response,
    *,
    expected_status: int,
    expected_code: str,
) -> dict[str, Any]:
    assert resp.status_code == expected_status, (
        f"Kỳ vọng HTTP {expected_status}, nhận {resp.status_code}: {resp.text}"
    )
    assert "Traceback" not in resp.text, "Response lỗi không được để lộ Python stack trace"

    body = resp.json()
    error = body.get("error")
    assert isinstance(error, dict), f"Response lỗi phải theo envelope {{'error': ...}}: {body}"
    assert error.get("code") == expected_code, (
        f"Kỳ vọng error.code='{expected_code}', nhận '{error.get('code')}': {body}"
    )
    assert isinstance(error.get("message"), str) and error["message"].strip()
    assert isinstance(error.get("request_id"), str) and error["request_id"].strip()
    return error


def _list_environments(
    backend_client: httpx.Client, **params: Any
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    res = backend_client.get(ENVIRONMENTS_PATH, params=params)
    assert res.status_code == 200, f"GET {ENVIRONMENTS_PATH} thất bại ({res.status_code}): {res.text}"
    body = res.json()
    data = body.get("data")
    assert isinstance(data, list), f"body['data'] phải là list: {body}"
    meta = body.get("meta")
    _assert_valid_meta(meta, expect_pagination=True)
    return data, meta


def _get_environment_detail(backend_client: httpx.Client, env_id: str) -> dict[str, Any]:
    res = backend_client.get(f"{ENVIRONMENTS_PATH}/{env_id}")
    assert res.status_code == 200, (
        f"GET {ENVIRONMENTS_PATH}/{env_id} thất bại ({res.status_code}): {res.text}"
    )
    body = res.json()
    _assert_valid_meta(body.get("meta"), expect_pagination=False)
    detail = body.get("data")
    assert isinstance(detail, dict), f"body['data'] phải là dict: {body}"
    _assert_environment_summary(detail)
    assert isinstance(detail.get("metadata"), dict), (
        f"EnvironmentDetail phải có metadata dict: {detail}"
    )
    return detail


def _try_create_environment(
    backend_client: httpx.Client, payload: dict[str, Any]
) -> str | None:
    """Tạo môi trường mới nếu backend mở POST /api/v1/environments; trả None nếu 405."""
    res = backend_client.post(ENVIRONMENTS_PATH, json=payload)
    if res.status_code == 405:
        return None
    assert res.status_code in (200, 201), (
        f"POST {ENVIRONMENTS_PATH} thất bại ({res.status_code}): {res.text}"
    )
    body = res.json()
    data = body.get("data", body)
    env_id = data.get("id")
    assert env_id, f"POST {ENVIRONMENTS_PATH} không trả về id: {body}"
    return str(env_id)


def _safe_delete_environment(backend_client: httpx.Client, env_id: str) -> None:
    """Dọn dẹp bản ghi test nếu endpoint DELETE tồn tại; bỏ qua an toàn nếu 404/405."""
    res = backend_client.delete(f"{ENVIRONMENTS_PATH}/{env_id}")
    if res.status_code in (200, 204, 404, 405):
        return
    raise AssertionError(
        f"DELETE {ENVIRONMENTS_PATH}/{env_id} trả về status bất thường {res.status_code}: {res.text}"
    )


@pytest.mark.api
def test_env_01_and_dc_01_on_prem_local_and_dc_isolation(backend_client: httpx.Client):
    """TC-ENV-01 & TC-DC-01: Local và Data Center cùng type=ON_PREM nhưng tách biệt bằng environment_id."""
    suffix = _short_id()
    local_name = f"qa-local-{suffix}"
    dc_name = f"qa-dc-{suffix}"
    created_ids: list[str] = []

    try:
        local_id = _try_create_environment(
            backend_client,
            {
                "name": local_name,
                "type": "ON_PREM",
                "description": "QA local lab environment",
                "metadata": {"env": "local", "site": "lab-local", "simulation": False},
            },
        )
        if local_id is not None:
            created_ids.append(local_id)

        dc_id = _try_create_environment(
            backend_client,
            {
                "name": dc_name,
                "type": "ON_PREM",
                "description": "QA simulated data center",
                "metadata": {"env": "dc", "dc": "DC-HCM-01", "rack": "RACK-A04", "simulation": True},
            },
        )
        if dc_id is not None:
            created_ids.append(dc_id)

        on_prem_items, _ = _list_environments(backend_client, type="ON_PREM", page_size=100)
        for item in on_prem_items:
            _assert_environment_summary(item, expected_type="ON_PREM")

        if local_id is not None and dc_id is not None:
            assert local_id != dc_id
            items_by_id = {item["id"]: item for item in on_prem_items}
            assert local_id in items_by_id
            assert dc_id in items_by_id

            local_detail = _get_environment_detail(backend_client, local_id)
            dc_detail = _get_environment_detail(backend_client, dc_id)
            assert local_detail["id"] != dc_detail["id"]
            assert local_detail["type"] == "ON_PREM"
            assert dc_detail["type"] == "ON_PREM"
            assert dc_detail["metadata"].get("dc") == "DC-HCM-01"
            assert dc_detail["metadata"].get("rack") == "RACK-A04"

            # Lọc q theo tên DC không được trả về bản ghi Local
            filtered_dc, _ = _list_environments(backend_client, type="ON_PREM", q=dc_name)
            filtered_ids = {item["id"] for item in filtered_dc}
            assert dc_id in filtered_ids
            assert local_id not in filtered_ids
        else:
            if not on_prem_items:
                pytest.skip(
                    "M05 chưa mở POST /api/v1/environments (405) và DB chưa có bản ghi ON_PREM được seed."
                )

            distinct_ids = {item["id"] for item in on_prem_items}
            assert len(distinct_ids) == len(on_prem_items), "Phát hiện trùng lặp environment_id"

            first_env = on_prem_items[0]
            detail = _get_environment_detail(backend_client, first_env["id"])
            assert detail["id"] == first_env["id"]
            assert detail["type"] == "ON_PREM"

            searched, _ = _list_environments(backend_client, type="ON_PREM", q=first_env["name"])
            assert any(item["id"] == first_env["id"] for item in searched)
    finally:
        for env_id in created_ids:
            _safe_delete_environment(backend_client, env_id)


@pytest.mark.api
def test_env_02_and_cloud_01_cloud_and_on_prem_filter_isolation(backend_client: httpx.Client):
    """TC-ENV-02 & TC-CLOUD-01: Lọc type=CLOUD và ON_PREM độc lập, không trộn lẫn dữ liệu."""
    suffix = _short_id()
    cloud_name = f"qa-cloud-{suffix}"
    onprem_name = f"qa-dc-{suffix}"
    created_ids: list[str] = []

    try:
        cloud_id = _try_create_environment(
            backend_client,
            {
                "name": cloud_name,
                "type": "CLOUD",
                "description": "QA simulated cloud environment",
                "metadata": {"provider": "aws", "region": "ap-southeast-1", "simulation": True},
            },
        )
        if cloud_id is not None:
            created_ids.append(cloud_id)

        onprem_id = _try_create_environment(
            backend_client,
            {
                "name": onprem_name,
                "type": "ON_PREM",
                "description": "QA on-prem isolation peer",
                "metadata": {"dc": "DC-HCM-01", "rack": "RACK-B01", "simulation": True},
            },
        )
        if onprem_id is not None:
            created_ids.append(onprem_id)

        cloud_items, _ = _list_environments(backend_client, type="CLOUD", page_size=100)
        onprem_items, _ = _list_environments(backend_client, type="ON_PREM", page_size=100)

        for item in cloud_items:
            _assert_environment_summary(item, expected_type="CLOUD")
        for item in onprem_items:
            _assert_environment_summary(item, expected_type="ON_PREM")

        cloud_ids = {item["id"] for item in cloud_items}
        onprem_ids = {item["id"] for item in onprem_items}
        assert cloud_ids.isdisjoint(onprem_ids), (
            f"Phát hiện trộn lẫn environment_id giữa CLOUD và ON_PREM: {cloud_ids & onprem_ids}"
        )

        if cloud_id is not None:
            assert cloud_id in cloud_ids
            assert cloud_id not in onprem_ids
            detail = _get_environment_detail(backend_client, cloud_id)
            assert detail["metadata"].get("provider") == "aws"
            assert detail["metadata"].get("region") == "ap-southeast-1"
        else:
            if not cloud_items:
                pytest.skip(
                    "M05 chưa mở POST /api/v1/environments (405) và DB chưa có bản ghi CLOUD được seed."
                )
            detail = _get_environment_detail(backend_client, cloud_items[0]["id"])
            assert detail["type"] == "CLOUD"
    finally:
        for env_id in created_ids:
            _safe_delete_environment(backend_client, env_id)


@pytest.mark.api
def test_api_03_patch_environment_and_conflict_handling(backend_client: httpx.Client):
    """API-003: Cập nhật description/metadata qua PATCH và hoàn tác an toàn trong finally."""
    suffix = _short_id()
    created_ids: list[str] = []
    target_id: str | None = None
    original_description: str | None = None
    original_metadata: dict[str, Any] | None = None

    try:
        target_id = _try_create_environment(
            backend_client,
            {
                "name": f"qa-patch-{suffix}",
                "type": "CLOUD",
                "description": "Initial QA environment",
                "metadata": {"provider": "aws", "region": "ap-southeast-1"},
            },
        )
        if target_id is not None:
            created_ids.append(target_id)
        else:
            existing, _ = _list_environments(backend_client, page_size=20)
            if not existing:
                pytest.skip("DB chưa có bản ghi environment để kiểm thử PATCH /api/v1/environments/{id}.")
            target_id = existing[0]["id"]

        before = _get_environment_detail(backend_client, target_id)
        original_description = before.get("description")
        original_metadata = dict(before.get("metadata") or {})

        updated_desc = f"QA verified description {suffix}"
        updated_meta = {**original_metadata, "qa_marker": suffix}
        patch_res = backend_client.patch(
            f"{ENVIRONMENTS_PATH}/{target_id}",
            json={"description": updated_desc, "metadata": updated_meta},
        )
        assert patch_res.status_code == 200, (
            f"PATCH {ENVIRONMENTS_PATH}/{target_id} thất bại ({patch_res.status_code}): {patch_res.text}"
        )
        patch_body = patch_res.json()
        _assert_valid_meta(patch_body.get("meta"), expect_pagination=False)
        assert patch_body["data"]["description"] == updated_desc
        assert patch_body["data"]["metadata"].get("qa_marker") == suffix

        # Kiểm tra 409 CONFLICT nếu có >= 2 môi trường trong DB
        all_envs, _ = _list_environments(backend_client, page_size=20)
        other_env = next((e for e in all_envs if e["id"] != target_id), None)
        if other_env is not None:
            conflict_res = backend_client.patch(
                f"{ENVIRONMENTS_PATH}/{target_id}",
                json={"name": other_env["name"]},
            )
            _assert_error_envelope(
                conflict_res, expected_status=409, expected_code="CONFLICT"
            )
    finally:
        if target_id is not None and not created_ids and original_metadata is not None:
            backend_client.patch(
                f"{ENVIRONMENTS_PATH}/{target_id}",
                json={"description": original_description, "metadata": original_metadata},
            )
        for env_id in created_ids:
            _safe_delete_environment(backend_client, env_id)


@pytest.mark.api
def test_api_06_environments_negative_validation_and_not_found(backend_client: httpx.Client):
    """TC-API-06: Kiểm thử enum/query/path validation (422) và tài nguyên không tồn tại (404)."""
    # 1. Sai enum type -> 422 VALIDATION_ERROR
    res_bad_type = backend_client.get(ENVIRONMENTS_PATH, params={"type": "INVALID_ENV"})
    _assert_error_envelope(res_bad_type, expected_status=422, expected_code="VALIDATION_ERROR")

    # 2. Sai sort whitelist -> 422 VALIDATION_ERROR
    res_bad_sort = backend_client.get(ENVIRONMENTS_PATH, params={"sort": "unknown_field"})
    _assert_error_envelope(res_bad_sort, expected_status=422, expected_code="VALIDATION_ERROR")

    # 3. Sai page_size (> 100) -> 422 VALIDATION_ERROR
    res_bad_page = backend_client.get(ENVIRONMENTS_PATH, params={"page_size": 999})
    _assert_error_envelope(res_bad_page, expected_status=422, expected_code="VALIDATION_ERROR")

    # 4. Path id không phải UUID hợp lệ -> 422 VALIDATION_ERROR
    res_bad_uuid = backend_client.get(f"{ENVIRONMENTS_PATH}/not-a-uuid")
    _assert_error_envelope(res_bad_uuid, expected_status=422, expected_code="VALIDATION_ERROR")

    # 5. GET id UUID không tồn tại -> 404 NOT_FOUND
    missing_id = str(uuid.uuid4())
    res_get_404 = backend_client.get(f"{ENVIRONMENTS_PATH}/{missing_id}")
    _assert_error_envelope(res_get_404, expected_status=404, expected_code="NOT_FOUND")

    # 6. PATCH id UUID không tồn tại -> 404 NOT_FOUND
    res_patch_404 = backend_client.patch(
        f"{ENVIRONMENTS_PATH}/{missing_id}",
        json={"description": "non-existent"},
    )
    _assert_error_envelope(res_patch_404, expected_status=404, expected_code="NOT_FOUND")

    # 7. PATCH body vi phạm min_length=2 -> 422 VALIDATION_ERROR
    res_patch_422 = backend_client.patch(
        f"{ENVIRONMENTS_PATH}/{missing_id}",
        json={"name": "x"},
    )
    _assert_error_envelope(res_patch_422, expected_status=422, expected_code="VALIDATION_ERROR")
