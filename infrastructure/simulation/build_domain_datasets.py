#!/usr/bin/env python3
"""Build separate 24-hour Cloud and DC replay traces from public sample data."""

import argparse
import csv
from datetime import datetime
from pathlib import Path
import re


GOOGLE_FILES = {
    "cloud": "google-cell-a.csv",
    "dc": "google-cell-b.csv",
}
NAB_FILES = {
    "disk": "nab-disk-write.csv",
    "network": "nab-network-in.csv",
}
OPENSTACK_LOG = "loghub-openstack.csv"
BGL_LOG = "loghub-bgl.csv"
HTTP_STATUS_PATTERN = re.compile(r"\bstatus:\s*(\d{3})\b")
HTTP_LATENCY_PATTERN = re.compile(r"\btime:\s*([0-9]+(?:\.[0-9]+)?)\b")

CLOUD_FIELDS = [
    "timestamp",
    "cpu_usage",
    "memory_usage",
    "nab_disk_write_bytes_peak",
    "nab_network_in_bytes_peak",
    "log_event_count",
    "log_warning_count",
    "log_error_count",
    "http_request_count",
    "http_4xx_count",
    "http_5xx_count",
    "http_latency_seconds",
]
DC_FIELDS = [
    "timestamp",
    "cpu_usage",
    "memory_usage",
    "log_event_count",
    "log_warning_count",
    "log_error_count",
    "log_fatal_count",
    "log_anomaly_count",
]


def _read_csv(path):
    with path.open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if not reader.fieldnames:
            raise ValueError(f"{path} has no CSV header")
        return reader.fieldnames, list(reader)


def _required_columns(path, actual, required):
    missing = sorted(set(required) - set(actual))
    if missing:
        raise ValueError(f"{path} is missing required columns: {', '.join(missing)}")


def _number(path, row_number, field, raw):
    try:
        value = float(raw)
    except (TypeError, ValueError) as error:
        raise ValueError(
            f"{path} row {row_number} has invalid {field}: {raw!r}"
        ) from error
    if value < 0:
        raise ValueError(f"{path} row {row_number} has negative {field}: {raw!r}")
    return value


def _load_google_trace(path):
    headers, rows = _read_csv(path)
    _required_columns(path, headers, ["timestamp", "cpu_usage", "memory_usage"])
    points = []
    for row_number, row in enumerate(rows, start=2):
        timestamp = _number(path, row_number, "timestamp", row["timestamp"]) / 1_000_000
        cpu = _number(path, row_number, "cpu_usage", row["cpu_usage"])
        memory = (
            _number(path, row_number, "memory_usage", row["memory_usage"])
            if row["memory_usage"].strip()
            else ""
        )
        if points and timestamp <= points[-1]["timestamp"]:
            raise ValueError(f"{path} timestamps must be strictly increasing")
        points.append(
            {"timestamp": timestamp, "cpu_usage": cpu, "memory_usage": memory}
        )
    if len(points) < 2:
        raise ValueError(f"{path} must contain at least two data rows")
    return points


def _load_nab_series(path):
    headers, rows = _read_csv(path)
    _required_columns(path, headers, ["timestamp", "value"])
    points = []
    for row_number, row in enumerate(rows, start=2):
        try:
            timestamp = datetime.fromisoformat(row["timestamp"].strip())
        except ValueError as error:
            raise ValueError(
                f"{path} row {row_number} has invalid timestamp: {row['timestamp']!r}"
            ) from error
        points.append(
            (timestamp, _number(path, row_number, "value", row["value"]))
        )
    if not points:
        raise ValueError(f"{path} has no data rows")
    return sorted(points, key=lambda point: point[0])


def _resample_nab_series(points, target_count):
    start = points[0][0]
    duration = (points[-1][0] - start).total_seconds()
    buckets = [[] for _ in range(target_count)]
    for timestamp, value in points:
        ratio = (timestamp - start).total_seconds() / duration if duration else 0
        slot = min(target_count - 1, int(ratio * (target_count - 1) + 0.5))
        buckets[slot].append(value)

    values = []
    for slot, bucket in enumerate(buckets):
        if bucket:
            values.append(max(bucket))
        else:
            nearest_source = round(slot * (len(points) - 1) / (target_count - 1))
            values.append(points[nearest_source][1])
    return values


def _event_slot(timestamp, start, duration, target_count):
    if not duration:
        return 0
    ratio = (timestamp - start).total_seconds() / duration
    return min(target_count - 1, int(ratio * (target_count - 1) + 0.5))


def _log_counts(target_count):
    return [
        {
            "log_event_count": 0,
            "log_warning_count": 0,
            "log_error_count": 0,
        }
        for _ in range(target_count)
    ]


def _load_openstack_metrics(path, target_count):
    headers, rows = _read_csv(path)
    _required_columns(path, headers, ["Date", "Time", "Level", "Content"])
    events = []
    for row_number, row in enumerate(rows, start=2):
        try:
            timestamp = datetime.fromisoformat(
                f"{row['Date'].strip()}T{row['Time'].strip()}"
            )
        except ValueError as error:
            raise ValueError(
                f"{path} row {row_number} has invalid Date/Time"
            ) from error
        events.append((timestamp, row))
    if not events:
        raise ValueError(f"{path} has no data rows")

    start = min(event[0] for event in events)
    duration = (max(event[0] for event in events) - start).total_seconds()
    buckets = _log_counts(target_count)
    for timestamp, row in events:
        bucket = buckets[_event_slot(timestamp, start, duration, target_count)]
        bucket["log_event_count"] += 1
        level = row["Level"].strip().upper()
        if level in {"WARN", "WARNING"}:
            bucket["log_warning_count"] += 1
        if level in {"ERROR", "CRITICAL", "FATAL", "SEVERE"}:
            bucket["log_error_count"] += 1

        content = row["Content"]
        status_match = HTTP_STATUS_PATTERN.search(content)
        latency_match = HTTP_LATENCY_PATTERN.search(content)
        status = int(status_match.group(1)) if status_match else None
        latency = float(latency_match.group(1)) if latency_match else None
        if status is not None:
            bucket.setdefault("http_request_count", 0)
            bucket["http_request_count"] += 1
            if 400 <= status < 500:
                bucket.setdefault("http_4xx_count", 0)
                bucket["http_4xx_count"] += 1
            elif 500 <= status < 600:
                bucket.setdefault("http_5xx_count", 0)
                bucket["http_5xx_count"] += 1
            if latency is not None and latency >= 0:
                bucket.setdefault("_latency_sum", 0.0)
                bucket.setdefault("_latency_count", 0)
                bucket["_latency_sum"] += latency
                bucket["_latency_count"] += 1

    for bucket in buckets:
        bucket["http_request_count"] = bucket.get("http_request_count", 0)
        bucket["http_4xx_count"] = bucket.get("http_4xx_count", 0)
        bucket["http_5xx_count"] = bucket.get("http_5xx_count", 0)
        latency_count = bucket.pop("_latency_count", 0)
        latency_sum = bucket.pop("_latency_sum", 0.0)
        bucket["http_latency_seconds"] = (
            latency_sum / latency_count if latency_count else ""
        )
    return buckets


def _load_bgl_metrics(path, target_count):
    headers, rows = _read_csv(path)
    _required_columns(path, headers, ["Timestamp", "Level", "Label"])
    events = []
    for row_number, row in enumerate(rows, start=2):
        timestamp_seconds = _number(
            path, row_number, "Timestamp", row["Timestamp"]
        )
        events.append((datetime.fromtimestamp(timestamp_seconds), row))
    if not events:
        raise ValueError(f"{path} has no data rows")

    start = min(event[0] for event in events)
    duration = (max(event[0] for event in events) - start).total_seconds()
    buckets = _log_counts(target_count)
    for timestamp, row in events:
        bucket = buckets[_event_slot(timestamp, start, duration, target_count)]
        bucket.setdefault("log_fatal_count", 0)
        bucket.setdefault("log_anomaly_count", 0)
        bucket["log_event_count"] += 1
        level = row["Level"].strip().upper()
        if level in {"WARN", "WARNING"}:
            bucket["log_warning_count"] += 1
        if level in {"ERROR", "CRITICAL", "FATAL", "SEVERE"}:
            bucket["log_error_count"] += 1
        if row["Label"].strip() not in {"", "-"}:
            bucket["log_anomaly_count"] += 1
        if level in {"FATAL", "CRITICAL"}:
            bucket["log_fatal_count"] += 1

    for bucket in buckets:
        bucket.setdefault("log_fatal_count", 0)
        bucket.setdefault("log_anomaly_count", 0)
    return buckets


def _write_trace(path, fields, google_points, added_metrics):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for index, point in enumerate(google_points):
            row = {
                "timestamp": point["timestamp"],
                "cpu_usage": point["cpu_usage"],
                "memory_usage": point["memory_usage"],
            }
            row.update(added_metrics[index])
            writer.writerow(row)


def build_domain_datasets(source_root, cloud_output=None, dc_output=None):
    source_root = Path(source_root)
    cloud_output = Path(cloud_output or source_root / "cloud" / "cloud.csv")
    dc_output = Path(dc_output or source_root / "dc" / "dc.csv")

    cloud_google = _load_google_trace(
        source_root / "google-cluster" / GOOGLE_FILES["cloud"]
    )
    dc_google = _load_google_trace(source_root / "google-cluster" / GOOGLE_FILES["dc"])
    if len(cloud_google) != len(dc_google):
        raise ValueError("Google Cloud and DC traces must have the same number of rows")
    cloud_timestamps = [point["timestamp"] for point in cloud_google]
    dc_timestamps = [point["timestamp"] for point in dc_google]
    if cloud_timestamps != dc_timestamps:
        raise ValueError("Google Cloud and DC traces must share the same timestamps")
    intervals = {
        later - earlier
        for earlier, later in zip(cloud_timestamps, cloud_timestamps[1:])
    }
    if len(intervals) != 1:
        raise ValueError("Google replay timestamps must be evenly spaced")

    target_count = len(cloud_google)
    nab_disk = _resample_nab_series(
        _load_nab_series(source_root / "nab" / NAB_FILES["disk"]), target_count
    )
    nab_network = _resample_nab_series(
        _load_nab_series(source_root / "nab" / NAB_FILES["network"]), target_count
    )
    cloud_logs = _load_openstack_metrics(
        source_root / "loghub" / OPENSTACK_LOG, target_count
    )
    dc_logs = _load_bgl_metrics(source_root / "loghub" / BGL_LOG, target_count)

    cloud_metrics = []
    dc_metrics = []
    for index in range(target_count):
        cloud_metrics.append(
            {
                "nab_disk_write_bytes_peak": nab_disk[index],
                "nab_network_in_bytes_peak": nab_network[index],
                **cloud_logs[index],
            }
        )
        dc_metrics.append(dc_logs[index])

    _write_trace(cloud_output, CLOUD_FIELDS, cloud_google, cloud_metrics)
    _write_trace(dc_output, DC_FIELDS, dc_google, dc_metrics)
    return cloud_output, dc_output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default_root = Path(__file__).resolve().parents[2] / "datasets"
    parser.add_argument("--source-root", type=Path, default=default_root)
    parser.add_argument(
        "--cloud-output",
        type=Path,
        default=default_root / "cloud" / "cloud.csv",
    )
    parser.add_argument(
        "--dc-output",
        type=Path,
        default=default_root / "dc" / "dc.csv",
    )
    args = parser.parse_args()
    cloud_output, dc_output = build_domain_datasets(
        args.source_root, args.cloud_output, args.dc_output
    )
    print(f"Cloud dataset: {cloud_output}")
    print(f"DC dataset: {dc_output}")


if __name__ == "__main__":
    main()
