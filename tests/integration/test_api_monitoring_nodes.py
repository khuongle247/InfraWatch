import json
import math
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pytest


NODES_PATH = "/api/v1/nodes"
MONITORING_NODES_PATH = "/api/v1/monitoring/nodes"

# Đồng bộ trực tiếp với backend/app/schemas/metrics.py (PR #49)
NODE_METRIC_UNITS: dict[str, str] = {
    "cpu_usage_percent": "percent",
    "memory_usage_percent": "percent",
    "disk_usage_percent": "percent",
    "network_receive_bytes_per_sec": "bytes_per_second",
    "network_transmit_bytes_per_sec": "bytes_per_second",
    "disk_read_bytes_per_sec": "bytes_per_second",
    "disk_write_bytes_per_sec": "bytes_per_second",
    "temperature_celsius": "celsius",
}
MIN_STEP_SECONDS = 15
MAX_POINTS = 1440
MAX_RANGE_DAYS = 30
PROMETHEUS_NODE_JOB_REGEX = "node-exporter-(local|cloud|dc)"
DATA_TRUTH_TOLERANCE = 0.1


def _skip_if_unavailable(res: httpx.Response, endpoint_label: str) -> None:
    if res.status_code in (401, 403):
        pytest.skip(
            f"Blocked: {endpoint_label} yêu cầu xác thực/quyền (HTTP {res.status_code})."
        )
    if res.status_code in (404, 405, 501, 503):
        pytest.skip(
            f"Blocked: {endpoint_label} chưa sẵn sàng hoặc thiếu DB (HTTP {res.status_code})."
        )


def _assert_meta(body: dict[str, Any], res: httpx.Response) -> dict[str, Any]:
    meta = body.get("meta")
    assert isinstance(meta, dict), f"Thiếu meta dict trong response: {body}"
    request_id = meta.get("request_id")
    assert isinstance(request_id, str) and request_id.strip(), (
        f"Thiếu meta.request_id hợp lệ: {meta}"
    )
    header_request_id = res.headers.get("X-Request-ID")
    if header_request_id:
        assert request_id == header_request_id, (
            f"meta.request_id ({request_id}) không khớp X-Request-ID ({header_request_id})."
        )
    return meta


def _assert_error_response(
    res: httpx.Response,
    *,
    expected_status: int,
    expected_code: str,
) -> dict[str, Any]:
    assert res.status_code == expected_status, (
        f"Kỳ vọng HTTP {expected_status}, nhận {res.status_code}: {res.text}"
    )
    assert "Traceback" not in res.text, "Response lỗi không được để lộ stack trace"
    body = res.json()
    error = body.get("error")
    assert isinstance(error, dict), f"Response lỗi thiếu envelope 'error': {body}"
    request_id = error.get("request_id")
    assert isinstance(request_id, str) and request_id.strip(), (
        f"Response lỗi thiếu error.request_id: {error}"
    )
    header_request_id = res.headers.get("X-Request-ID")
    if header_request_id:
        assert request_id == header_request_id, (
            f"error.request_id ({request_id}) không khớp X-Request-ID ({header_request_id})."
        )
    assert error.get("code") == expected_code, (
        f"Kỳ vọng error.code='{expected_code}', nhận '{error.get('code')}': {body}"
    )
    return body


def _parse_utc_timestamp(raw: Any, *, field_name: str) -> datetime:
    assert isinstance(raw, str) and raw.strip(), (
        f"{field_name} phải là chuỗi ISO 8601 UTC hợp lệ, nhận: {raw!r}"
    )
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    parsed = datetime.fromisoformat(normalized)
    assert parsed.tzinfo is not None and parsed.utcoffset() == timedelta(0), (
        f"{field_name} phải có múi giờ UTC (offset 0), nhận: {raw!r}"
    )
    return parsed


def _is_finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _format_utc_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fetch_first_node_or_skip(backend_client: httpx.Client) -> dict[str, Any]:
    res = backend_client.get(NODES_PATH, params={"page_size": 20})
    _skip_if_unavailable(res, f"GET {NODES_PATH}")
    assert res.status_code == 200, (
        f"GET {NODES_PATH} thất bại ({res.status_code}): {res.text}"
    )
    nodes = res.json().get("data")
    assert isinstance(nodes, list), f"data từ {NODES_PATH} phải là list: {res.text}"
    if not nodes:
        pytest.skip(
            f"Blocked: DB chưa có bản ghi node để kiểm thử {MONITORING_NODES_PATH}/{{id}}."
        )
    return nodes[0]


def _prom_instant_value(
    prom_client: httpx.Client, expression: str, at_ts: float
) -> float | None:
    res = prom_client.get(
        "/api/v1/query", params={"query": expression, "time": at_ts}
    )
    if res.status_code != 200:
        return None
    payload = res.json()
    if payload.get("status") != "success":
        return None
    result = payload.get("data", {}).get("result") or []
    if not result:
        return None
    raw_value = result[0].get("value", [None, None])[1]
    val = float(raw_value)
    return val if math.isfinite(val) else None


def _build_node_cross_check_expressions(node_id: str) -> dict[str, str]:
    regex = json.dumps(PROMETHEUS_NODE_JOB_REGEX, ensure_ascii=False)
    nid = json.dumps(node_id, ensure_ascii=False)
    job = f"job=~{regex},node_id={nid}"
    return {
        "cpu_usage_percent": (
            "avg(100 * (1 - avg by (node_id, instance) "
            f'(rate(node_cpu_seconds_total{{{job},mode="idle"}}[5m]))))'
        ),
        "memory_usage_percent": (
            f"avg(100 * (1 - node_memory_MemAvailable_bytes{{{job}}} "
            f"/ node_memory_MemTotal_bytes{{{job}}}))"
        ),
    }


@pytest.mark.api
def test_api_16_monitoring_node_instant_metrics_contract(
    backend_client: httpx.Client, prom_client: httpx.Client
):
    """API-016 / TC-API-02 / TC-DATA-01 / TC-HLT-01: Contract metrics tức thời của node."""
    target = _fetch_first_node_or_skip(backend_client)
    target_uuid = str(target["id"])
    target_node_id = str(target["node_id"])
    url = f"{MONITORING_NODES_PATH}/{target_uuid}"

    # 1. Mặc định (bỏ qua metrics) -> trả đủ tối đa 8 chỉ số node
    res = backend_client.get(url)
    if res.status_code in (401, 403, 405, 501):
        pytest.skip(f"Blocked: GET {url} chưa khả dụng (HTTP {res.status_code}).")
    assert res.status_code == 200, (
        f"GET {url} thất bại ({res.status_code}): {res.text}"
    )

    body = res.json()
    _assert_meta(body, res)
    data = body.get("data")
    assert isinstance(data, dict), f"body['data'] phải là dict: {body}"
    assert data.get("target_id") == target_uuid
    assert data.get("target_type") == "node"

    metrics = data.get("metrics")
    assert isinstance(metrics, dict), f"data.metrics phải là dict: {data}"
    assert 0 < len(metrics) <= len(NODE_METRIC_UNITS), (
        f"Số lượng metric vượt giới hạn {len(NODE_METRIC_UNITS)}: {list(metrics)}"
    )
    assert set(metrics) == set(NODE_METRIC_UNITS), (
        f"Danh sách metric mặc định lệch contract: {set(metrics) ^ set(NODE_METRIC_UNITS)}"
    )

    parsed_timestamps: dict[str, datetime] = {}
    for key, entry in metrics.items():
        assert isinstance(entry, dict), f"Metric '{key}' phải là dict: {entry}"
        assert set(entry.keys()) == {"value", "unit", "timestamp"}, (
            f"Metric '{key}' sai khóa schema: {entry}"
        )
        assert entry["unit"] == NODE_METRIC_UNITS[key], (
            f"Metric '{key}' sai đơn vị: nhận {entry['unit']!r}, kỳ vọng {NODE_METRIC_UNITS[key]!r}"
        )
        # DR-009 / TC-HLT-01: khi thiếu/stale dữ liệu, value và timestamp phải đồng thời null (không ép thành 0)
        if entry["value"] is None:
            assert entry["timestamp"] is None, (
                f"Metric '{key}' thiếu value nhưng vẫn có timestamp: {entry}"
            )
        else:
            assert _is_finite_number(entry["value"]), (
                f"Metric '{key}' có giá trị không hữu hạn: {entry['value']!r}"
            )
            parsed_timestamps[key] = _parse_utc_timestamp(
                entry["timestamp"], field_name=f"metrics.{key}.timestamp"
            )

    # 2. Lọc metrics trùng lặp phải được deduplicate đúng thứ tự
    dedup_res = backend_client.get(
        url,
        params={"metrics": "cpu_usage_percent, cpu_usage_percent, memory_usage_percent"},
    )
    assert dedup_res.status_code == 200, dedup_res.text
    dedup_metrics = dedup_res.json().get("data", {}).get("metrics", {})
    assert list(dedup_metrics.keys()) == ["cpu_usage_percent", "memory_usage_percent"]

    # 3. Đối chiếu chéo cơ bản với Prometheus cùng mốc thời gian (TC-DATA-01..03)
    cross_exprs = _build_node_cross_check_expressions(target_node_id)
    for key, expr in cross_exprs.items():
        api_entry = metrics[key]
        if api_entry["value"] is None:
            continue
        try:
            prom_value = _prom_instant_value(
                prom_client, expr, parsed_timestamps[key].timestamp()
            )
        except httpx.RequestError:
            # Prometheus không truy cập trực tiếp được từ môi trường chạy pytest -> chỉ bỏ qua bước đối chiếu chéo
            break
        if prom_value is not None:
            assert abs(api_entry["value"] - prom_value) <= DATA_TRUTH_TOLERANCE, (
                f"Lệch số liệu PromQL <-> API cho '{key}' trên {target_node_id}: "
                f"api={api_entry['value']}, prom={prom_value}, tol={DATA_TRUTH_TOLERANCE}"
            )


@pytest.mark.api
def test_api_18_monitoring_node_range_metrics_utc_and_order(
    backend_client: httpx.Client,
):
    """API-018 / TC-API-02 / TC-DATA-02: Contract chuỗi thời gian UTC, thứ tự tăng dần và giới hạn điểm."""
    target = _fetch_first_node_or_skip(backend_client)
    target_uuid = str(target["id"])
    url = f"{MONITORING_NODES_PATH}/{target_uuid}/range"

    to_dt = datetime.now(timezone.utc).replace(microsecond=0)
    from_dt = to_dt - timedelta(minutes=15)
    from_str = _format_utc_z(from_dt)
    to_str = _format_utc_z(to_dt)
    metric_keys = ["cpu_usage_percent", "memory_usage_percent"]

    # 1. Truyền step tường minh ("1m") -> kỳ vọng step_seconds=60 và đúng 15 điểm (bao gồm from, loại trừ to)
    explicit_res = backend_client.get(
        url,
        params={
            "metrics": ",".join(metric_keys),
            "from": from_str,
            "to": to_str,
            "step": "1m",
        },
    )
    if explicit_res.status_code in (401, 403, 405, 501):
        pytest.skip(f"Blocked: GET {url} chưa khả dụng (HTTP {explicit_res.status_code}).")
    assert explicit_res.status_code == 200, (
        f"GET {url} thất bại ({explicit_res.status_code}): {explicit_res.text}"
    )

    body = explicit_res.json()
    _assert_meta(body, explicit_res)
    data = body.get("data")
    assert isinstance(data, dict), f"body['data'] phải là dict: {body}"
    assert data.get("target_id") == target_uuid
    assert data.get("target_type") == "node"
    assert _parse_utc_timestamp(data.get("from"), field_name="data.from") == from_dt
    assert _parse_utc_timestamp(data.get("to"), field_name="data.to") == to_dt
    assert data.get("step_seconds") == 60

    series_list = data.get("series")
    assert isinstance(series_list, list) and len(series_list) == len(metric_keys)
    assert [s.get("metric") for s in series_list] == metric_keys

    for series in series_list:
        metric_name = series["metric"]
        assert series.get("unit") == NODE_METRIC_UNITS[metric_name]
        points = series.get("points")
        assert isinstance(points, list) and 0 < len(points) <= MAX_POINTS
        assert len(points) == 15

        prev_ts: datetime | None = None
        for idx, point in enumerate(points):
            assert isinstance(point, dict) and set(point.keys()) == {"timestamp", "value"}
            ts = _parse_utc_timestamp(
                point["timestamp"], field_name=f"{metric_name}.points[{idx}].timestamp"
            )
            assert from_dt <= ts < to_dt, (
                f"Mốc thời gian {ts} ngoài khoảng [from={from_dt}, to={to_dt})"
            )
            assert ts == from_dt + timedelta(seconds=idx * 60), (
                f"Mốc thời gian điểm {idx} lệch bước 60s: {ts}"
            )
            if prev_ts is not None:
                assert ts > prev_ts, f"Chuỗi thời gian không tăng dần: {prev_ts} -> {ts}"
            prev_ts = ts
            if point["value"] is not None:
                assert _is_finite_number(point["value"]), (
                    f"Điểm {idx} của '{metric_name}' không hữu hạn: {point['value']!r}"
                )

    # 2. Bỏ qua step -> backend tự chọn bước tối thiểu 15s (900s / 300 -> 15s, 60 điểm <= 1440)
    auto_res = backend_client.get(
        url,
        params={
            "metrics": "cpu_usage_percent",
            "from": from_str,
            "to": to_str,
        },
    )
    assert auto_res.status_code == 200, auto_res.text
    auto_data = auto_res.json().get("data", {})
    assert auto_data.get("step_seconds") == MIN_STEP_SECONDS
    auto_points = auto_data["series"][0]["points"]
    assert len(auto_points) == 60 and len(auto_points) <= MAX_POINTS


@pytest.mark.api
def test_api_16_18_monitoring_nodes_negative_validation(
    backend_client: httpx.Client,
):
    """TC-API-06 / API-016 / API-018: Kiểm thử biên 404 NOT_FOUND, 422 VALIDATION_ERROR & RANGE_TOO_LARGE."""
    missing_uuid = str(uuid.uuid4())
    valid_window = {
        "metrics": "cpu_usage_percent",
        "from": "2026-12-17T06:00:00Z",
        "to": "2026-12-17T07:00:00Z",
        "step": "1m",
    }

    # 1. Node UUID không tồn tại -> 404 NOT_FOUND trên cả 2 endpoint
    missing_instant = backend_client.get(f"{MONITORING_NODES_PATH}/{missing_uuid}")
    if missing_instant.status_code in (401, 403, 405, 501):
        pytest.skip(
            f"Blocked: GET {MONITORING_NODES_PATH}/{{id}} chưa khả dụng (HTTP {missing_instant.status_code})."
        )
    _assert_error_response(
        missing_instant, expected_status=404, expected_code="NOT_FOUND"
    )

    missing_range = backend_client.get(
        f"{MONITORING_NODES_PATH}/{missing_uuid}/range", params=valid_window
    )
    _assert_error_response(
        missing_range, expected_status=404, expected_code="NOT_FOUND"
    )

    # 2. Các tình huống biên đầu vào không hợp lệ -> 422 VALIDATION_ERROR
    instant_url = f"{MONITORING_NODES_PATH}/{missing_uuid}"
    range_url = f"{instant_url}/range"
    all_valid_metrics = ",".join(NODE_METRIC_UNITS)

    invalid_cases: list[tuple[str, Any, str]] = [
        # UUID sai định dạng
        (f"{MONITORING_NODES_PATH}/not-a-uuid", {}, "VALIDATION_ERROR"),
        (f"{MONITORING_NODES_PATH}/not-a-uuid/range", valid_window, "VALIDATION_ERROR"),
        # metrics sai / rỗng / vượt 8 khóa hợp lệ / tham số lặp / tham số lạ
        (instant_url, {"metrics": ""}, "VALIDATION_ERROR"),
        (instant_url, {"metrics": "container_cpu_usage_percent"}, "VALIDATION_ERROR"),
        (instant_url, {"metrics": "cpu_usage_percent,"}, "VALIDATION_ERROR"),
        (instant_url, {"metrics": f"{all_valid_metrics},unknown_metric"}, "VALIDATION_ERROR"),
        (instant_url, [("metrics", "cpu_usage_percent"), ("metrics", "memory_usage_percent")], "VALIDATION_ERROR"),
        (instant_url, {"query": "up"}, "VALIDATION_ERROR"),
        # Thiếu tham số bắt buộc trên /range
        (range_url, {"from": valid_window["from"], "to": valid_window["to"]}, "VALIDATION_ERROR"),
        (range_url, {"metrics": "cpu_usage_percent", "to": valid_window["to"]}, "VALIDATION_ERROR"),
        (range_url, {"metrics": "cpu_usage_percent", "from": valid_window["from"]}, "VALIDATION_ERROR"),
        # Timestamp sai chuẩn UTC (không có hậu tố Z)
        (range_url, {**valid_window, "from": "2026-12-17T06:00:00+07:00"}, "VALIDATION_ERROR"),
        (range_url, {**valid_window, "from": "2026-12-17T06:00:00"}, "VALIDATION_ERROR"),
        (range_url, {**valid_window, "from": "1765951200"}, "VALIDATION_ERROR"),
        # from >= to
        (range_url, {**valid_window, "to": valid_window["from"]}, "VALIDATION_ERROR"),
        (range_url, {**valid_window, "from": "2026-12-17T08:00:00Z"}, "VALIDATION_ERROR"),
        # step sai định dạng hoặc < 15s
        (range_url, {**valid_window, "step": "0"}, "VALIDATION_ERROR"),
        (range_url, {**valid_window, "step": "-1"}, "VALIDATION_ERROR"),
        (range_url, {**valid_window, "step": "14s"}, "VALIDATION_ERROR"),
        (range_url, {**valid_window, "step": "1.5m"}, "VALIDATION_ERROR"),
        (range_url, {**valid_window, "step": "1d"}, "VALIDATION_ERROR"),
        (range_url, {**valid_window, "step": "15ms"}, "VALIDATION_ERROR"),
        # Vượt trần 30 ngày / 1.440 điểm -> 422 RANGE_TOO_LARGE
        (
            range_url,
            {
                **valid_window,
                "from": _format_utc_z(
                    datetime(2026, 12, 17, 7, tzinfo=timezone.utc)
                    - timedelta(days=MAX_RANGE_DAYS + 1)
                ),
                "step": "1h",
            },
            "RANGE_TOO_LARGE",
        ),
        (
            range_url,
            {
                **valid_window,
                "from": "2026-12-16T07:00:00Z",
                "to": "2026-12-17T07:00:01Z",
                "step": "1m",
            },
            "RANGE_TOO_LARGE",
        ),
    ]

    for url, params, expected_code in invalid_cases:
        res = backend_client.get(url, params=params)
        _assert_error_response(
            res, expected_status=422, expected_code=expected_code
        )
