import tempfile
import unittest
from pathlib import Path

from infrastructure.simulation.baseline import load_baseline_snapshot


class BaselineSnapshotTests(unittest.TestCase):
    def test_domain_baseline_is_median_of_normal_samples_and_ignores_blank_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dc.csv"
            path.write_text(
                "timestamp,cpu_usage,memory_usage,log_error_count,"
                "log_fatal_count,log_anomaly_count,http_latency_seconds\n"
                "1,10,100,0,0,0,\n"
                "2,20,200,2,1,0,0.5\n"
                "3,100,1000,9,8,2,1.5\n",
                encoding="utf-8",
            )

            snapshot = load_baseline_snapshot(path, "dc_node")

        self.assertEqual(snapshot.values["cpu_usage"], 15)
        self.assertEqual(snapshot.values["memory_usage"], 150)
        self.assertEqual(snapshot.values["log_error_count"], 1)
        self.assertEqual(snapshot.values["log_fatal_count"], 0.5)
        self.assertEqual(snapshot.values["log_anomaly_count"], 0)
        self.assertEqual(snapshot.values["http_latency_seconds"], 0.5)
        self.assertEqual(snapshot.reference_maxima["cpu_usage"], 100)

    def test_cloud_baseline_uses_all_samples_and_rejects_empty_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cloud.csv"
            path.write_text(
                "timestamp,cpu_usage,memory_usage\n"
                "1,10,100\n"
                "2,20,\n",
                encoding="utf-8",
            )
            snapshot = load_baseline_snapshot(path, "cloud_instance")
            path.write_text(
                "timestamp,cpu_usage,memory_usage\n", encoding="utf-8"
            )

            with self.assertRaisesRegex(ValueError, "no samples"):
                load_baseline_snapshot(path, "cloud_instance")

        self.assertEqual(snapshot.values["cpu_usage"], 15)
        self.assertEqual(snapshot.values["memory_usage"], 100)


if __name__ == "__main__":
    unittest.main()
