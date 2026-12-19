"""Compare Swagger CPU/RAM responses with Prometheus at the same evaluation times.

Run from backend/ with --prometheus-url and --node-id to collect direct observations.
Omit both to verify existing captures offline using only the Python standard library.
"""
import argparse
import csv
import json
import math
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

METRICS = ("cpu_usage_percent", "memory_usage_percent")


def utc(text):
    dt = datetime.fromisoformat(text)
    if dt.utcoffset() != timedelta(0):
        raise ValueError(f"Expected UTC timestamp, got {text}")
    return dt


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def collect(directory, url, node_id, instant, window):
    import httpx

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from app.services.node_metrics import node_expressions

    expressions = node_expressions(node_id)
    with httpx.Client(base_url=url.rstrip("/"), timeout=15) as client:
        for api, endpoint in (("016", "query"), ("018", "query_range")):
            captures = {}
            for metric in METRICS:
                params = {"query": expressions[metric]}
                if api == "016":
                    params["time"] = instant["metrics"][metric]["timestamp"]
                    if not params["time"]:
                        raise ValueError(f"Missing instant sample for {metric}")
                else:
                    params.update(start=window["from"], end=window["to"], step=window["step_seconds"])
                response = client.get(f"/api/v1/{endpoint}", params=params)
                response.raise_for_status()
                captures[metric] = {"params": params, "response": response.json()}
            (directory / f"prometheus-{api}.json").write_text(
                json.dumps(captures, indent=2, allow_nan=False) + "\n", encoding="utf-8"
            )


def single_series(capture, kind):
    payload = capture["response"]
    if payload["status"] != "success" or payload["data"]["resultType"] != kind:
        raise ValueError(f"Expected a successful {kind} response")
    series, = payload["data"]["result"]
    return series


def compare(directory, instant, window):
    if instant["target_id"] != window["target_id"] or any(
        response["target_type"] != "node" for response in (instant, window)
    ):
        raise ValueError("Different targets")
    series = {s["metric"]: s for s in window["series"]}
    if set(instant["metrics"]) != set(METRICS) or len(window["series"]) != 2 or set(series) != set(METRICS):
        raise ValueError("Expected exactly CPU and RAM")
    direct = read_json(directory / "prometheus-016.json")
    ranges = read_json(directory / "prometheus-018.json")
    if len({utc(m["timestamp"]) for m in instant["metrics"].values()}) != 1:
        raise ValueError("Different evaluation times for CPU and RAM")
    start, end = utc(window["from"]), utc(window["to"])
    step = window["step_seconds"]
    if step <= 0 or end <= start:
        raise ValueError("Invalid time range")
    count = math.ceil((end - start).total_seconds() / step)
    rows = []

    def check(api, metric, point, raw, expected):
        timestamp = datetime.fromtimestamp(raw[0], UTC)
        if utc(point["timestamp"]) != expected or timestamp != expected:
            raise ValueError(f"{api} {metric} timestamp mismatch at {expected}")
        a, b = point["value"], float(raw[1])
        if a is None or not math.isfinite(a) or not math.isfinite(b):
            raise ValueError(f"{api} {metric} missing data at {expected}")
        rows.append([api, metric, point["timestamp"], a, b, abs(a - b),
                     "PASS" if math.isclose(a, b, rel_tol=0, abs_tol=1e-12) else "FAIL"])

    for metric in METRICS:
        item = instant["metrics"][metric]
        if item["unit"] != "percent" or series[metric]["unit"] != "percent":
            raise ValueError("Unexpected unit")
        check("016", metric, item, single_series(direct[metric], "vector")["value"],
              utc(direct[metric]["params"]["time"]))
    for metric in METRICS:
        query = ranges[metric]["params"]
        if (query["start"], query["end"], query["step"]) != (window["from"], window["to"], step):
            raise ValueError("Different range parameters")
        if query["query"] != direct[metric]["params"]["query"]:
            raise ValueError("Different PromQL")
        raw = single_series(ranges[metric], "matrix")["values"]
        points = series[metric]["points"]
        # Only the optional inclusive end point may be dropped. Extra samples
        # outside the window or duplicates must fail the comparison.
        has_end = bool(raw) and datetime.fromtimestamp(raw[-1][0], UTC) == end
        filtered = raw[:-1] if has_end else raw
        if len(points) != count or len(filtered) != count:
            raise ValueError(f"{metric}: expected {count} samples, got {len(points)} and {len(filtered)}")
        for i, (point, sample) in enumerate(zip(points, filtered, strict=True)):
            check("018", metric, point, sample, start + timedelta(seconds=i * step))
        print(f"{metric}: Prometheus {len(raw)} -> {len(filtered)}, backend {len(points)}")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--prometheus-url")
    parser.add_argument("--node-id")
    args = parser.parse_args()
    if bool(args.prometheus_url) != bool(args.node_id):
        parser.error("Provide both --prometheus-url and --node-id to collect observations")
    instant, window = [read_json(args.directory / f"swagger-{api}.json")["data"] for api in ("016", "018")]
    if args.prometheus_url:
        collect(args.directory, args.prometheus_url, args.node_id, instant, window)
    rows = compare(args.directory, instant, window)
    with (args.directory / "comparison.csv").open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["api", "metric", "timestamp_utc", "backend", "prometheus", "absolute_error", "result"])
        writer.writerows(rows)
    print(f"{len(rows)} comparisons, max absolute error {max(row[-2] for row in rows)}")
    if any(row[-1] != "PASS" for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
