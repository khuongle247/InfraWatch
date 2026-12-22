import csv
import math
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


@dataclass(frozen=True)
class BaselineSnapshot:
    values: Mapping[str, float | None]
    reference_maxima: Mapping[str, float]


def load_baseline_snapshot(
    path: str | Path, profile: str
) -> BaselineSnapshot:
    if profile not in {"cloud_instance", "dc_node"}:
        raise ValueError("profile must be cloud_instance or dc_node")

    with Path(path).open(newline="", encoding="utf-8-sig") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None or not {
            "timestamp",
            "cpu_usage",
            "memory_usage",
        }.issubset(reader.fieldnames):
            raise ValueError(
                "Baseline CSV must contain timestamp,cpu_usage,memory_usage columns"
            )
        if len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError("Baseline CSV contains duplicate column names")
        if profile == "dc_node" and "log_anomaly_count" not in reader.fieldnames:
            raise ValueError(
                "DC baseline CSV must contain log_anomaly_count for reference filtering"
            )

        all_values: dict[str, list[float]] = {
            field: [] for field in reader.fieldnames if field != "timestamp"
        }
        normal_values = {field: [] for field in all_values}
        row_count = 0
        normal_count = 0
        for line_number, row in enumerate(reader, start=2):
            row_count += 1
            parsed: dict[str, float] = {}
            for field in all_values:
                raw = row[field]
                if raw is None or not raw.strip():
                    continue
                try:
                    value = float(raw)
                except ValueError as error:
                    raise ValueError(
                        f"Baseline CSV line {line_number} has invalid {field}"
                    ) from error
                if not math.isfinite(value) or value < 0:
                    raise ValueError(
                        f"Baseline CSV line {line_number} {field} must be finite and non-negative"
                    )
                parsed[field] = value
                all_values[field].append(value)

            timestamp_raw = row["timestamp"]
            try:
                timestamp = float(timestamp_raw)
            except (TypeError, ValueError) as error:
                raise ValueError(
                    f"Baseline CSV line {line_number} has invalid timestamp"
                ) from error
            if not math.isfinite(timestamp) or timestamp < 0:
                raise ValueError(
                    f"Baseline CSV line {line_number} timestamp must be finite and non-negative"
                )

            is_normal = (
                profile != "dc_node"
                or parsed.get("log_anomaly_count", 0) == 0
            )
            if is_normal:
                normal_count += 1
                for field, value in parsed.items():
                    normal_values[field].append(value)

    if not row_count:
        raise ValueError("Baseline CSV contains no samples")
    if not normal_count:
        raise ValueError("Baseline CSV contains no normal reference samples")

    values = {
        field: statistics.median(samples) if samples else None
        for field, samples in normal_values.items()
    }
    if values["cpu_usage"] is None:
        raise ValueError("Baseline CSV has no normal cpu_usage values")
    return BaselineSnapshot(
        values=values,
        reference_maxima={
            field: max(samples) for field, samples in all_values.items() if samples
        },
    )
