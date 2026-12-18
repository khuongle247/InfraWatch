import uuid
from typing import Any
import httpx
import pytest


OVERVIEW_PATH = "/api/v1/monitoring/overview"
NODES_PATH = "/api/v1/nodes"
CONTAINERS_PATH = "/api/v1/containers"
ENVIRONMENTS_PATH = "/api/v1/environments"


def _skip_if_route_unimplemented(res: httpx.Response, endpoint_label: str) -> None:
    if res.status_code in (404, 501):
        pytest.skip(
            f"M05 chưa triển khai route {endpoint_label} (HTTP {res.status_code})."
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


def _assert_non_negative_counts(
    block: Any, required_keys: tuple[str, ...], *, block_name: str
) -> None:
    assert isinstance(block, dict), f"Khối '{block_name}' phải là dict: {block}"
    for key in required_keys:
        val = block.get(key)
        assert isinstance(val, int) and val >= 0, (
            f"'{block_name}.{key}' phải là số nguyên >= 0, nhận: {val}"
        )


def _assert_error_response(
    res: httpx.Response,
    *,
    expected_statuses: tuple[int, ...],
    expected_code: str | None = None,
) -> None:
    assert res.status_code in expected_statuses, (
        f"Kỳ vọng HTTP {expected_statuses}, nhận {res.status_code}: {res.text}"
    )
    assert "Traceback" not in res.text, "Response lỗi không được để lộ stack trace"
    body = res.json()
    error = body.get("error")
    if isinstance(error, dict) and expected_code is not None:
        assert error.get("code") == expected_code, (
            f"Kỳ vọng error.code='{expected_code}', nhận '{error.get('code')}': {body}"
        )


def _fetch_environments(backend_client: httpx.Client) -> list[dict[str, Any]]:
    res = backend_client.get(ENVIRONMENTS_PATH, params={"page_size": 100})
    if res.status_code != 200:
        return []
    return res.json().get("data") or []


def _fetch_nodes_or_skip(
    backend_client: httpx.Client, **params: Any
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    res = backend_client.get(NODES_PATH, params=params)
    _skip_if_route_unimplemented(res, f"GET {NODES_PATH}")
    assert res.status_code == 200, f"GET {NODES_PATH} thất bại ({res.status_code}): {res.text}"
    body = res.json()
    _assert_meta(body, expect_pagination=True)
    data = body.get("data")
    assert isinstance(data, list), f"data phải là list: {body}"
    return data, body["meta"]


@pytest.mark.api
def test_api_02_monitoring_overview_structure(
    backend_client: httpx.Client, api_base_url: str
):
    """TC-API-02: Kiểm tra GET /api/v1/monitoring/overview trả cấu trúc tổng quan hợp lệ."""
    assert not api_base_url.endswith("/api/v1"), (
        f"api_base_url phải chuẩn hóa về gốc server, nhận: {api_base_url}"
    )

    res = backend_client.get(OVERVIEW_PATH)
    _skip_if_route_unimplemented(res, f"GET {OVERVIEW_PATH}")
    assert res.status_code == 200, f"GET {OVERVIEW_PATH} thất bại ({res.status_code}): {res.text}"

    body = res.json()
    _assert_meta(body, expect_pagination=False)
    data = body.get("data")
    assert isinstance(data, dict), f"body['data'] phải là dict: {body}"

    _assert_non_negative_counts(
        data.get("nodes"), ("total", "up", "down", "unknown"), block_name="nodes"
    )
    _assert_non_negative_counts(
        data.get("containers"),
        ("total", "running", "unknown"),
        block_name="containers",
    )

    if data.get("alerts") is not None:
        _assert_non_negative_counts(
            data["alerts"], ("firing", "critical", "warning"), block_name="alerts"
        )
    if data.get("incidents") is not None:
        _assert_non_negative_counts(
            data["incidents"], ("open", "detected"), block_name="incidents"
        )
    if data.get("data_sources") is not None:
        assert isinstance(data["data_sources"], dict)
        for src in ("postgresql", "prometheus", "alertmanager"):
            if src in data["data_sources"]:
                assert data["data_sources"][src].get("status") in {"UP", "DOWN"}

    # Kiểm tra lọc overview theo environment_id nếu DB đã có environment
    envs = _fetch_environments(backend_client)
    if envs:
        env_res = backend_client.get(
            OVERVIEW_PATH, params={"environment_id": envs[0]["id"]}
        )
        assert env_res.status_code == 200, (
            f"GET {OVERVIEW_PATH}?environment_id=... thất bại: {env_res.text}"
        )


@pytest.mark.api
def test_api_03_nodes_list_and_environment_filters(backend_client: httpx.Client):
    """TC-API-03: Kiểm tra GET /api/v1/nodes và bộ lọc environment_id / env_type / simulation metadata."""
    nodes, _ = _fetch_nodes_or_skip(backend_client, page_size=100)

    for node in nodes:
        for field in ("id", "node_id", "hostname", "environment_id"):
            assert field in node, f"Thiếu trường '{field}' trong node item: {node}"
        if "status" in node and node["status"] is not None:
            assert node["status"] in {"UP", "DOWN", "UNKNOWN"}
        if "env_type" in node and node["env_type"] is not None:
            assert node["env_type"] in {"CLOUD", "ON_PREM"}

    # Kiểm tra lọc theo từng loại môi trường ON_PREM / CLOUD (không trộn lẫn)
    for env_type in ("ON_PREM", "CLOUD"):
        filtered, _ = _fetch_nodes_or_skip(
            backend_client, env_type=env_type, page_size=100
        )
        for node in filtered:
            if "env_type" in node and node["env_type"] is not None:
                assert node["env_type"] == env_type, (
                    f"Node {node.get('node_id')} có env_type={node['env_type']}, kỳ vọng {env_type}"
                )

    # Kiểm tra lọc theo environment_id từ /api/v1/environments
    envs = _fetch_environments(backend_client)
    for env in envs[:3]:
        env_nodes, _ = _fetch_nodes_or_skip(
            backend_client, environment_id=env["id"], page_size=100
        )
        for node in env_nodes:
            assert str(node["environment_id"]) == str(env["id"]), (
                f"Node {node.get('node_id')} không thuộc environment_id={env['id']}"
            )
            meta = node.get("metadata")
            if isinstance(meta, dict) and meta.get("simulation") is True:
                if env["type"] == "CLOUD":
                    assert node.get("provider") or node.get("region"), (
                        f"Node mô phỏng Cloud thiếu provider/region: {node}"
                    )
                elif env["type"] == "ON_PREM":
                    assert (
                        node.get("dc")
                        or node.get("rack")
                        or meta.get("dc")
                        or meta.get("env") == "local"
                    ), f"Node On-Prem thiếu metadata định danh (dc/rack/env): {node}"


@pytest.mark.api
def test_api_03_node_detail_and_not_found(backend_client: httpx.Client):
    """TC-API-03 / API-007: Kiểm tra GET /api/v1/nodes/{id} và 404 khi id không tồn tại."""
    nodes, _ = _fetch_nodes_or_skip(backend_client, page_size=20)

    missing_res = backend_client.get(f"{NODES_PATH}/{uuid.uuid4()}")
    _assert_error_response(
        missing_res, expected_statuses=(404,), expected_code="NOT_FOUND"
    )

    if not nodes:
        pytest.skip("DB chưa có bản ghi node để kiểm tra chi tiết GET /api/v1/nodes/{id}.")

    target = nodes[0]
    detail_res = backend_client.get(f"{NODES_PATH}/{target['id']}")
    assert detail_res.status_code == 200, (
        f"GET {NODES_PATH}/{target['id']} thất bại ({detail_res.status_code}): {detail_res.text}"
    )
    body = detail_res.json()
    _assert_meta(body, expect_pagination=False)
    detail = body.get("data", {})
    assert str(detail.get("id")) == str(target["id"])
    assert detail.get("node_id") == target["node_id"]


@pytest.mark.api
def test_api_43_patch_node_metadata_and_negative_cases(backend_client: httpx.Client):
    """API-043: Kiểm tra PATCH /api/v1/nodes/{id} cập nhật & hoàn tác an toàn + lỗi 404/422."""
    nodes, _ = _fetch_nodes_or_skip(backend_client, page_size=20)

    # Kiểm tra route PATCH /nodes/{id} đã được gắn với UUID ngẫu nhiên (chờ 404 hoặc skip nếu 405/501)
    missing_patch = backend_client.patch(
        f"{NODES_PATH}/{uuid.uuid4()}",
        json={"is_monitored": True},
    )
    if missing_patch.status_code in (405, 501):
        pytest.skip(f"M05 chưa mở PATCH {NODES_PATH}/{{id}} (HTTP {missing_patch.status_code}).")
    _assert_error_response(
        missing_patch, expected_statuses=(404,), expected_code="NOT_FOUND"
    )

    # Payload hoặc UUID sai kiểu -> 422 VALIDATION_ERROR
    invalid_uuid_patch = backend_client.patch(
        f"{NODES_PATH}/not-a-uuid",
        json={"is_monitored": True},
    )
    _assert_error_response(
        invalid_uuid_patch, expected_statuses=(422,), expected_code="VALIDATION_ERROR"
    )

    if not nodes:
        pytest.skip("DB chưa có bản ghi node để kiểm thử cập nhật PATCH /api/v1/nodes/{id}.")

    target_id = str(nodes[0]["id"])
    detail_res = backend_client.get(f"{NODES_PATH}/{target_id}")
    assert detail_res.status_code == 200
    before = detail_res.json().get("data", {})
    original_metadata = dict(before.get("metadata") or {})
    original_is_monitored = before.get("is_monitored", True)

    invalid_body_patch = backend_client.patch(
        f"{NODES_PATH}/{target_id}",
        json={"ip_address": "not-an-ip-address"},
    )
    _assert_error_response(
        invalid_body_patch, expected_statuses=(422,), expected_code="VALIDATION_ERROR"
    )

    qa_marker = uuid.uuid4().hex[:8]
    updated_metadata = {**original_metadata, "qa_patch_marker": qa_marker}
    toggled_monitored = not bool(original_is_monitored)

    try:
        patch_res = backend_client.patch(
            f"{NODES_PATH}/{target_id}",
            json={"metadata": updated_metadata, "is_monitored": toggled_monitored},
        )
        assert patch_res.status_code == 200, (
            f"PATCH {NODES_PATH}/{target_id} thất bại ({patch_res.status_code}): {patch_res.text}"
        )
        patch_body = patch_res.json()
        _assert_meta(patch_body, expect_pagination=False)
        patched_data = patch_body.get("data", {})
        assert patched_data.get("metadata", {}).get("qa_patch_marker") == qa_marker
        if "is_monitored" in patched_data:
            assert patched_data["is_monitored"] is toggled_monitored
    finally:
        backend_client.patch(
            f"{NODES_PATH}/{target_id}",
            json={"metadata": original_metadata, "is_monitored": original_is_monitored},
        )


@pytest.mark.api
def test_api_04_containers_list_and_filters(backend_client: httpx.Client):
    """TC-API-04: Kiểm tra GET /api/v1/containers và bộ lọc node_id / environment_id."""
    res = backend_client.get(CONTAINERS_PATH, params={"page_size": 100})
    _skip_if_route_unimplemented(res, f"GET {CONTAINERS_PATH}")
    assert res.status_code == 200, f"GET {CONTAINERS_PATH} thất bại ({res.status_code}): {res.text}"

    body = res.json()
    _assert_meta(body, expect_pagination=True)
    containers = body.get("data")
    assert isinstance(containers, list), f"data phải là list: {body}"

    for item in containers:
        for field in ("id", "name", "node_id"):
            assert field in item, f"Thiếu trường '{field}' trong container item: {item}"
        assert "runtime_id" in item or "container_id" in item, (
            f"Thiếu trường định danh runtime_id/container_id: {item}"
        )
        if "status" in item and item["status"] is not None:
            assert item["status"] in {
                "RUNNING",
                "EXITED",
                "PAUSED",
                "RESTARTING",
                "DEAD",
                "UNKNOWN",
            }

    # Kiểm tra bộ lọc node_id nếu đã có danh sách container
    if containers:
        sample_node_id = containers[0]["node_id"]
        by_node = backend_client.get(
            CONTAINERS_PATH, params={"node_id": sample_node_id, "page_size": 100}
        )
        assert by_node.status_code == 200, (
            f"GET {CONTAINERS_PATH}?node_id=... thất bại: {by_node.text}"
        )
        by_node_body = by_node.json()
        _assert_meta(by_node_body, expect_pagination=True)
        for item in by_node_body.get("data") or []:
            assert str(item["node_id"]) == str(sample_node_id)

    # Kiểm tra bộ lọc environment_id nếu DB có environment
    envs = _fetch_environments(backend_client)
    if envs:
        by_env = backend_client.get(
            CONTAINERS_PATH, params={"environment_id": envs[0]["id"], "page_size": 100}
        )
        assert by_env.status_code == 200, (
            f"GET {CONTAINERS_PATH}?environment_id=... thất bại: {by_env.text}"
        )
        _assert_meta(by_env.json(), expect_pagination=True)


def _assert_grouped_buckets(
    groups: Any,
    *,
    top_key: str,
    nested_list_key: str,
    nested_name_key: str,
) -> None:
    assert isinstance(groups, list), f"groups phải là list: {groups}"
    for group in groups:
        assert isinstance(group, dict), f"Nhóm phải là dict: {group}"
        assert top_key in group, f"Thiếu trường '{top_key}' trong group: {group}"
        buckets = group.get(nested_list_key)
        assert isinstance(buckets, list), f"Thiếu '{nested_list_key}' dạng list: {group}"
        for bucket in buckets:
            assert isinstance(bucket, dict), f"Bucket '{nested_list_key}' phải là dict: {bucket}"
            assert nested_name_key in bucket, (
                f"Thiếu trường '{nested_name_key}' trong bucket: {bucket}"
            )
            _assert_non_negative_counts(
                bucket,
                ("total", "up", "down", "unknown"),
                block_name=f"{nested_list_key}[{bucket.get(nested_name_key)}]",
            )
            assert bucket["total"] == bucket["up"] + bucket["down"] + bucket["unknown"], (
                f"Tổng node không khớp up+down+unknown: {bucket}"
            )
            nodes = bucket.get("nodes")
            assert isinstance(nodes, list), f"'{nested_list_key}.nodes' phải là list: {bucket}"
            for node in nodes:
                for field in ("id", "node_id", "hostname", "status"):
                    assert field in node, f"NodeSummary thiếu trường '{field}': {node}"


def _assert_latest_metrics_shape(metrics: Any, *, context: str) -> None:
    if metrics is None:
        return
    assert isinstance(metrics, dict), f"latest_metrics ({context}) phải là dict hoặc null: {metrics}"
    for key in ("cpu_usage_percent", "memory_usage_bytes", "collected_at"):
        assert key in metrics, f"latest_metrics ({context}) thiếu trường '{key}': {metrics}"


@pytest.mark.api
def test_api_05_nodes_filter_options_and_validation(backend_client: httpx.Client):
    """TC-API-03, TC-API-06 (API-005): Kiểm tra GET /api/v1/nodes/filter-options và kiểm tra UUID lỗi."""
    res = backend_client.get(f"{NODES_PATH}/filter-options")
    _skip_if_route_unimplemented(res, f"GET {NODES_PATH}/filter-options")
    assert res.status_code == 200, (
        f"GET {NODES_PATH}/filter-options thất bại ({res.status_code}): {res.text}"
    )

    body = res.json()
    _assert_meta(body, expect_pagination=False)
    data = body.get("data")
    assert isinstance(data, dict), f"data phải là dict: {body}"
    for field in ("providers", "regions", "dcs", "racks", "statuses"):
        assert isinstance(data.get(field), list), (
            f"filter-options.{field} phải là list: {data}"
        )

    envs = _fetch_environments(backend_client)
    if envs:
        env_res = backend_client.get(
            f"{NODES_PATH}/filter-options", params={"environment_id": envs[0]["id"]}
        )
        assert env_res.status_code == 200, (
            f"GET {NODES_PATH}/filter-options?environment_id=... thất bại: {env_res.text}"
        )
        _assert_meta(env_res.json(), expect_pagination=False)

    bad_res = backend_client.get(
        f"{NODES_PATH}/filter-options", params={"environment_id": "invalid-uuid"}
    )
    _assert_error_response(bad_res, expected_statuses=(422,))


@pytest.mark.api
def test_api_06_nodes_grouped_dc_rack_and_provider_region(backend_client: httpx.Client):
    """TC-API-03, TC-DC-01 (API-006): Kiểm tra GET /api/v1/nodes/grouped theo dc_rack và provider_region."""
    dc_res = backend_client.get(f"{NODES_PATH}/grouped", params={"group_by": "dc_rack"})
    _skip_if_route_unimplemented(dc_res, f"GET {NODES_PATH}/grouped")
    assert dc_res.status_code == 200, (
        f"GET {NODES_PATH}/grouped?group_by=dc_rack thất bại ({dc_res.status_code}): {dc_res.text}"
    )
    dc_body = dc_res.json()
    _assert_meta(dc_body, expect_pagination=False)
    dc_data = dc_body.get("data")
    assert isinstance(dc_data, dict) and dc_data.get("group_by") == "dc_rack", dc_body
    _assert_grouped_buckets(
        dc_data.get("groups"),
        top_key="dc",
        nested_list_key="racks",
        nested_name_key="rack",
    )

    prov_res = backend_client.get(
        f"{NODES_PATH}/grouped", params={"group_by": "provider_region"}
    )
    assert prov_res.status_code == 200, (
        f"GET {NODES_PATH}/grouped?group_by=provider_region thất bại: {prov_res.text}"
    )
    prov_body = prov_res.json()
    _assert_meta(prov_body, expect_pagination=False)
    prov_data = prov_body.get("data")
    assert isinstance(prov_data, dict) and prov_data.get("group_by") == "provider_region", prov_body
    _assert_grouped_buckets(
        prov_data.get("groups"),
        top_key="provider",
        nested_list_key="regions",
        nested_name_key="region",
    )

    envs = _fetch_environments(backend_client)
    if envs:
        env_grouped = backend_client.get(
            f"{NODES_PATH}/grouped", params={"environment_id": envs[0]["id"]}
        )
        assert env_grouped.status_code == 200, env_grouped.text

    bad_res = backend_client.get(
        f"{NODES_PATH}/grouped", params={"group_by": "invalid_grouping"}
    )
    _assert_error_response(bad_res, expected_statuses=(422,))


@pytest.mark.api
def test_api_08_09_node_subresources_containers_and_services(backend_client: httpx.Client):
    """TC-API-03, TC-API-06 (API-008, API-009): Kiểm tra GET /nodes/{id}/containers, /services và 404."""
    nodes, _ = _fetch_nodes_or_skip(backend_client, page_size=20)
    if not nodes:
        pytest.skip("Blocked: chưa có bản ghi node trong DB để kiểm thử /nodes/{id}/containers và /services.")

    node_uuid = nodes[0]["id"]

    containers_res = backend_client.get(
        f"{NODES_PATH}/{node_uuid}/containers", params={"page_size": 50}
    )
    _skip_if_route_unimplemented(containers_res, f"GET {NODES_PATH}/{{id}}/containers")
    assert containers_res.status_code == 200, (
        f"GET {NODES_PATH}/{node_uuid}/containers thất bại: {containers_res.text}"
    )
    c_body = containers_res.json()
    _assert_meta(c_body, expect_pagination=True)
    assert isinstance(c_body.get("data"), list), c_body
    for item in c_body["data"]:
        for field in ("id", "name", "status"):
            assert field in item, f"Container item thiếu trường '{field}': {item}"

    services_res = backend_client.get(
        f"{NODES_PATH}/{node_uuid}/services", params={"page_size": 50}
    )
    _skip_if_route_unimplemented(services_res, f"GET {NODES_PATH}/{{id}}/services")
    assert services_res.status_code == 200, (
        f"GET {NODES_PATH}/{node_uuid}/services thất bại: {services_res.text}"
    )
    s_body = services_res.json()
    _assert_meta(s_body, expect_pagination=True)
    assert isinstance(s_body.get("data"), list), s_body
    for svc in s_body["data"]:
        for field in ("id", "name", "protocol", "endpoint_url", "is_monitored", "status"):
            assert field in svc, f"Service item thiếu trường '{field}': {svc}"

    missing_uuid = str(uuid.uuid4())
    for subresource in ("containers", "services"):
        missing_res = backend_client.get(f"{NODES_PATH}/{missing_uuid}/{subresource}")
        _assert_error_response(
            missing_res, expected_statuses=(404,), expected_code="NOT_FOUND"
        )


@pytest.mark.api
def test_api_container_detail_latest_metrics_and_not_found(backend_client: httpx.Client):
    """TC-API-04, TC-API-06: Kiểm tra GET /containers?include=latest_metrics, GET /containers/{id} và 404."""
    list_res = backend_client.get(
        CONTAINERS_PATH, params={"include": "latest_metrics", "page_size": 50}
    )
    _skip_if_route_unimplemented(list_res, f"GET {CONTAINERS_PATH}")
    assert list_res.status_code == 200, (
        f"GET {CONTAINERS_PATH}?include=latest_metrics thất bại: {list_res.text}"
    )
    list_body = list_res.json()
    _assert_meta(list_body, expect_pagination=True)
    items = list_body.get("data")
    assert isinstance(items, list), list_body
    for item in items:
        assert "name" in item, f"ContainerItem thiếu trường 'name': {item}"
        _assert_latest_metrics_shape(
            item.get("latest_metrics"), context=f"list:{item.get('name')}"
        )

    if not items:
        pytest.skip("Blocked: chưa có bản ghi container trong DB để kiểm thử GET /api/v1/containers/{id}.")

    container_uuid = items[0]["id"]
    detail_res = backend_client.get(
        f"{CONTAINERS_PATH}/{container_uuid}", params={"include": "latest_metrics"}
    )
    _skip_if_route_unimplemented(detail_res, f"GET {CONTAINERS_PATH}/{{id}}")
    assert detail_res.status_code == 200, (
        f"GET {CONTAINERS_PATH}/{container_uuid} thất bại ({detail_res.status_code}): {detail_res.text}"
    )
    detail_body = detail_res.json()
    _assert_meta(detail_body, expect_pagination=False)
    detail = detail_body.get("data")
    assert isinstance(detail, dict) and detail.get("id") == container_uuid, detail_body
    for field in ("name", "status", "node"):
        assert field in detail, f"ContainerDetail thiếu trường '{field}': {detail}"
    node_summary = detail.get("node")
    assert isinstance(node_summary, dict), f"ContainerDetail.node phải là dict: {detail}"
    for field in ("id", "node_id", "hostname", "status"):
        assert field in node_summary, f"ContainerDetail.node thiếu '{field}': {node_summary}"
    # GET /containers/{id} dùng response_model_exclude_unset=True -> latest_metrics có thể bị bỏ qua hoặc None
    _assert_latest_metrics_shape(detail.get("latest_metrics"), context=f"detail:{container_uuid}")

    missing_res = backend_client.get(f"{CONTAINERS_PATH}/{uuid.uuid4()}")
    _assert_error_response(
        missing_res, expected_statuses=(404,), expected_code="NOT_FOUND"
    )
