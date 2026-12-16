import argparse
import csv
import math
import os
import statistics
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Mapping, Sequence

if __package__:
    from .simulation import MAX_REPLAY_SAMPLES
else:
    from simulation import MAX_REPLAY_SAMPLES


TIMESTAMP_FACTORS = {
    "seconds": 1,
    "milliseconds": 1e-3,
    "microseconds": 1e-6,
    "nanoseconds": 1e-9,
}


@dataclass(frozen=True)
class NormalizationResult:
    sample_count: int
    first_timestamp: float
    last_timestamp: float
    baseline_value: float | None
    additional_baseline_values: Mapping[str, float] = field(default_factory=dict)


def parse_timestamp(value: str, unit: str) -> float:
    if unit == "iso8601":
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("ISO-8601 timestamps must include a timezone")
        timestamp = parsed.timestamp()
    else:
        timestamp = float(value) * TIMESTAMP_FACTORS[unit]
    if not math.isfinite(timestamp) or timestamp < 0:
        raise ValueError("timestamps must be finite and non-negative")
    return timestamp


def normalize_dataset(
    input_path: str | Path,
    output_path: str | Path,
    *,
    timestamp_column: str,
    value_column: str,
    timestamp_unit: str,
    additional_value_columns: Sequence[str] = (),
    limit: int = MAX_REPLAY_SAMPLES,
    baseline_normal_samples: int = 0,
) -> NormalizationResult:
    source = Path(input_path)
    destination = Path(output_path)
    if source.resolve() == destination.resolve():
        raise ValueError("Input and output paths must be different")
    if timestamp_column == value_column:
        raise ValueError("Timestamp and value columns must be different")
    additional_value_columns = tuple(additional_value_columns)
    if len(additional_value_columns) != len(set(additional_value_columns)):
        raise ValueError("Additional value columns must be unique")
    if any(column != "memory_bytes" for column in additional_value_columns):
        raise ValueError("Supported additional value column: memory_bytes")
    if set(additional_value_columns) & {
        timestamp_column,
        value_column,
        "timestamp",
        "value",
    }:
        raise ValueError(
            "Additional value columns must not duplicate timestamp or value"
        )
    if timestamp_unit not in {*TIMESTAMP_FACTORS, "iso8601"}:
        raise ValueError(f"Unsupported timestamp unit: {timestamp_unit}")
    if limit < 1 or limit > MAX_REPLAY_SAMPLES:
        raise ValueError(f"limit must be between 1 and {MAX_REPLAY_SAMPLES}")
    if baseline_normal_samples < 0 or baseline_normal_samples > limit:
        raise ValueError("baseline_normal_samples must be between 0 and limit")

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            newline="",
            encoding="utf-8",
            dir=destination.parent,
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            writer = csv.writer(temporary_file)
            writer.writerow(("timestamp", "value", *additional_value_columns))

            with source.open(newline="", encoding="utf-8-sig") as source_file:
                reader = csv.DictReader(source_file)
                if reader.fieldnames is None:
                    raise ValueError("Input CSV has no header")
                if len(reader.fieldnames) != len(set(reader.fieldnames)):
                    raise ValueError("Input CSV contains duplicate column names")
                missing_columns = {
                    timestamp_column,
                    value_column,
                    *additional_value_columns,
                }.difference(reader.fieldnames)
                if missing_columns:
                    raise ValueError(
                        "Input CSV is missing columns: "
                        + ", ".join(sorted(missing_columns))
                    )

                first_timestamp: float | None = None
                previous_timestamp = -math.inf
                last_timestamp = 0.0
                baseline_values: list[float] = []
                additional_baseline_values = {
                    column: [] for column in additional_value_columns
                }
                sample_count = 0
                for line_number, row in enumerate(reader, start=2):
                    if sample_count >= limit:
                        raise ValueError(
                            f"Input exceeds the configured limit of {limit} samples"
                        )
                    try:
                        timestamp = parse_timestamp(
                            row[timestamp_column], timestamp_unit
                        )
                        value = float(row[value_column])
                        additional_values = {
                            column: float(row[column])
                            for column in additional_value_columns
                        }
                    except (KeyError, TypeError, ValueError) as error:
                        raise ValueError(
                            f"Input CSV line {line_number} has invalid timestamp, "
                            "value, or additional metric"
                        ) from error
                    if not math.isfinite(value) or value < 0:
                        raise ValueError(
                            f"Input CSV line {line_number} value must be finite and non-negative"
                        )
                    for column, additional_value in additional_values.items():
                        if not math.isfinite(additional_value) or additional_value < 0:
                            raise ValueError(
                                f"Input CSV line {line_number} {column} must be finite and non-negative"
                            )
                    if timestamp <= previous_timestamp:
                        raise ValueError(
                            f"Input CSV line {line_number} timestamps must increase"
                        )
                    writer.writerow(
                        (
                            repr(timestamp),
                            repr(value),
                            *(
                                repr(additional_values[column])
                                for column in additional_value_columns
                            ),
                        )
                    )
                    if first_timestamp is None:
                        first_timestamp = timestamp
                    if sample_count < baseline_normal_samples:
                        baseline_values.append(value)
                        for column, additional_value in additional_values.items():
                            additional_baseline_values[column].append(
                                additional_value
                            )
                    previous_timestamp = timestamp
                    last_timestamp = timestamp
                    sample_count += 1

        if sample_count == 0 or first_timestamp is None:
            raise ValueError("Input CSV contains no samples")
        if baseline_normal_samples > sample_count:
            raise ValueError(
                "baseline_normal_samples exceeds the number of input samples"
            )
        os.replace(temporary_path, destination)
        temporary_path = None
        baseline_value = (
            statistics.median(baseline_values) if baseline_values else None
        )
        additional_baselines = {
            column: statistics.median(values)
            for column, values in additional_baseline_values.items()
            if values
        }
        return NormalizationResult(
            sample_count=sample_count,
            first_timestamp=first_timestamp,
            last_timestamp=last_timestamp,
            baseline_value=baseline_value,
            additional_baseline_values=additional_baselines,
        )
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert a selected source CSV into InfraWatch replay format."
    )
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("datasets/google-cluster/data-public/normalized.csv"),
    )
    parser.add_argument("--timestamp-column", required=True)
    parser.add_argument("--value-column", required=True)
    parser.add_argument(
        "--additional-value-column",
        action="append",
        choices=("memory_bytes",),
        default=[],
        help="Copy an additional numeric metric column into the replay CSV.",
    )
    parser.add_argument(
        "--timestamp-unit",
        choices=(*TIMESTAMP_FACTORS, "iso8601"),
        required=True,
    )
    parser.add_argument("--limit", type=int, default=MAX_REPLAY_SAMPLES)
    parser.add_argument(
        "--baseline-normal-samples",
        type=int,
        default=0,
        help="Calculate a median from this many initial samples known to be normal.",
    )
    args = parser.parse_args()

    result = normalize_dataset(
        args.input,
        args.output,
        timestamp_column=args.timestamp_column,
        value_column=args.value_column,
        timestamp_unit=args.timestamp_unit,
        additional_value_columns=args.additional_value_column,
        limit=args.limit,
        baseline_normal_samples=args.baseline_normal_samples,
    )
    print(
        f"Normalized {result.sample_count} samples to {args.output}; "
        f"source range={result.first_timestamp}..{result.last_timestamp}"
    )
    if result.baseline_value is not None:
        print(
            "Set SIMULATION_BASELINE_VALUE="
            f"{result.baseline_value:.12g} after confirming the selected samples are normal."
        )
    for column, value in result.additional_baseline_values.items():
        environment_name = f"SIMULATION_BASELINE_{column.upper()}"
        print(
            f"Set {environment_name}={value:.12g} after confirming the selected samples are normal."
        )


if __name__ == "__main__":
    main()
