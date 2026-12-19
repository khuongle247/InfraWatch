import csv
import tempfile
import unittest
from pathlib import Path

from infrastructure.simulation.build_domain_datasets import build_domain_datasets


class DomainDatasetBuilderTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        (self.root / "google-cluster").mkdir()
        (self.root / "nab").mkdir()
        (self.root / "loghub").mkdir()

    def write_csv(self, path, headers, rows):
        with path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=headers)
            writer.writeheader()
            writer.writerows(rows)

    def test_builds_cloud_and_dc_traces_from_separate_source_profiles(self):
        google_headers = ["timestamp", "cpu_usage", "memory_usage"]
        for cell, cpu in (("a", 10), ("b", 20)):
            self.write_csv(
                self.root / "google-cluster" / f"google-cell-{cell}.csv",
                google_headers,
                [
                    {"timestamp": 300_000_000, "cpu_usage": cpu, "memory_usage": 100},
                    {"timestamp": 600_000_000, "cpu_usage": cpu + 1, "memory_usage": 110},
                    {"timestamp": 900_000_000, "cpu_usage": cpu + 2, "memory_usage": 120},
                ],
            )

        nab_rows = [
            {"timestamp": f"2024-01-01 00:{minute:02d}:00", "value": value}
            for minute, value in ((0, 1), (5, 2), (10, 3))
        ]
        for filename in ("nab-disk-write.csv", "nab-network-in.csv"):
            self.write_csv(
                self.root / "nab" / filename,
                ["timestamp", "value"],
                nab_rows,
            )

        self.write_csv(
            self.root / "loghub" / "loghub-openstack.csv",
            ["Date", "Time", "Level", "Content"],
            [
                {
                    "Date": "2017-05-16",
                    "Time": "00:00:00",
                    "Level": "INFO",
                    "Content": "GET /servers status: 200 len: 10 time: 0.1",
                },
                {
                    "Date": "2017-05-16",
                    "Time": "00:10:00",
                    "Level": "WARNING",
                    "Content": "GET /servers status: 503 len: 10 time: 0.5",
                },
            ],
        )
        self.write_csv(
            self.root / "loghub" / "loghub-bgl.csv",
            ["Timestamp", "Level", "Label"],
            [
                {"Timestamp": 10, "Level": "INFO", "Label": "-"},
                {"Timestamp": 20, "Level": "FATAL", "Label": "APPREAD"},
                {"Timestamp": 30, "Level": "ERROR", "Label": "KERNDTLB"},
            ],
        )

        cloud_output = self.root / "cloud" / "cloud.csv"
        dc_output = self.root / "dc" / "dc.csv"
        build_domain_datasets(self.root, cloud_output, dc_output)

        with cloud_output.open(newline="", encoding="utf-8") as file:
            cloud_rows = list(csv.DictReader(file))
        with dc_output.open(newline="", encoding="utf-8") as file:
            dc_rows = list(csv.DictReader(file))

        self.assertEqual(len(cloud_rows), 3)
        self.assertEqual(len(dc_rows), 3)
        self.assertEqual(cloud_rows[0]["timestamp"], "300.0")
        self.assertEqual(cloud_rows[0]["cpu_usage"], "10.0")
        self.assertEqual(cloud_rows[1]["memory_usage"], "110.0")
        self.assertEqual(cloud_rows[-1]["nab_disk_write_bytes_peak"], "3.0")
        self.assertEqual(cloud_rows[-1]["nab_network_in_bytes_peak"], "3.0")
        self.assertEqual(cloud_rows[0]["http_request_count"], "1")
        self.assertEqual(cloud_rows[-1]["http_5xx_count"], "1")
        self.assertEqual(cloud_rows[-1]["http_latency_seconds"], "0.5")
        self.assertEqual(dc_rows[0]["cpu_usage"], "20.0")
        self.assertEqual(dc_rows[1]["log_fatal_count"], "1")
        self.assertEqual(dc_rows[1]["log_anomaly_count"], "1")
        self.assertEqual(dc_rows[-1]["log_error_count"], "1")

    def test_requires_matching_google_time_axes(self):
        headers = ["timestamp", "cpu_usage", "memory_usage"]
        rows = [
            {"timestamp": 300_000_000, "cpu_usage": 10, "memory_usage": 100},
            {"timestamp": 600_000_000, "cpu_usage": 11, "memory_usage": 110},
        ]
        self.write_csv(
            self.root / "google-cluster" / "google-cell-a.csv", headers, rows
        )
        self.write_csv(
            self.root / "google-cluster" / "google-cell-b.csv",
            headers,
            [
                {"timestamp": 300_000_000, "cpu_usage": 20, "memory_usage": 200},
                {"timestamp": 601_000_000, "cpu_usage": 21, "memory_usage": 210},
            ],
        )

        with self.assertRaisesRegex(ValueError, "share the same timestamps"):
            build_domain_datasets(
                self.root, self.root / "cloud.csv", self.root / "dc.csv"
            )


if __name__ == "__main__":
    unittest.main()
