import csv
import json
import tempfile
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from infrastructure.simulation.normalize_dataset import normalize_dataset
from infrastructure.simulation.simulation import Handler, ReplaySeries, load_service


class ReplaySeriesTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.directory = Path(self.temp_dir.name)

    def write_csv(self, content):
        path = self.directory / "input.csv"
        path.write_text(content, encoding="utf-8")
        return path

    def test_replay_advances_by_source_time_and_holds_last_sample(self):
        path = self.write_csv("timestamp,value\n100,0.2\n110,0.8\n")
        replay = ReplaySeries.from_csv(path, speed=2, started_at=50)

        before_next_sample = replay.current(now=54)
        at_last_sample = replay.current(now=55)

        self.assertEqual(before_next_sample.sample.value, 0.2)
        self.assertFalse(before_next_sample.eof)
        self.assertEqual(at_last_sample.sample.value, 0.8)
        self.assertTrue(at_last_sample.eof)

    def test_replay_rejects_non_increasing_timestamps_and_non_finite_values(self):
        for content in (
            "timestamp,value\n100,0.2\n100,0.3\n",
            "timestamp,value\n100,nan\n",
        ):
            with self.subTest(content=content):
                with self.assertRaises(ValueError):
                    ReplaySeries.from_csv(self.write_csv(content))


class SimulationExporterTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.directory = Path(self.temp_dir.name)

    def start_server(self, service):
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(Handler, service=service)
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}"

    def request(self, url):
        try:
            with urlopen(url, timeout=2) as response:
                return response.status, response.read().decode("utf-8")
        except HTTPError as error:
            try:
                return error.code, error.read().decode("utf-8")
            finally:
                error.close()

    def test_baseline_metrics_are_stable_and_health_identifies_role(self):
        service = load_service(
            {
                "NODE_ID": "cloud-instance-02",
                "SIMULATION_ROLE": "baseline",
                "SIMULATION_BASELINE_VALUE": "0.35",
            }
        )
        base_url = self.start_server(service)

        first_status, health_body = self.request(f"{base_url}/health")
        _, first_metrics = self.request(f"{base_url}/metrics")
        _, second_metrics = self.request(f"{base_url}/metrics")

        self.assertEqual(first_status, 200)
        self.assertEqual(json.loads(health_body)["role"], "baseline")
        self.assertIn("infrawatch_simulation_workload_value 0.35", first_metrics)
        self.assertIn(
            "infrawatch_simulation_workload_value 0.35", second_metrics
        )

    def test_missing_replay_data_is_reported_as_unhealthy(self):
        with self.assertLogs(level="ERROR"):
            service = load_service(
                {
                    "NODE_ID": "cloud-instance-01",
                    "SIMULATION_ROLE": "replay",
                    "SIMULATION_DATA_FILE": str(self.directory / "missing.csv"),
                }
            )
        base_url = self.start_server(service)

        health_status, health_body = self.request(f"{base_url}/health")
        metrics_status, _ = self.request(f"{base_url}/metrics")

        self.assertEqual(health_status, 503)
        self.assertIn("unavailable", json.loads(health_body)["status"])
        self.assertEqual(metrics_status, 503)

    def test_missing_baseline_value_is_reported_as_unhealthy(self):
        with self.assertLogs(level="ERROR"):
            service = load_service(
                {"NODE_ID": "dc-node-02", "SIMULATION_ROLE": "baseline"}
            )
        base_url = self.start_server(service)

        health_status, health_body = self.request(f"{base_url}/health")

        self.assertEqual(health_status, 503)
        self.assertIn("unavailable", json.loads(health_body)["status"])

    def test_unknown_endpoint_returns_not_found(self):
        service = load_service(
            {
                "NODE_ID": "cloud-instance-02",
                "SIMULATION_ROLE": "baseline",
                "SIMULATION_BASELINE_VALUE": "0.35",
            }
        )
        base_url = self.start_server(service)

        status, _ = self.request(f"{base_url}/unknown")

        self.assertEqual(status, 404)


class DatasetNormalizationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.directory = Path(self.temp_dir.name)

    def test_normalizer_converts_microseconds_and_calculates_selected_baseline(self):
        input_path = self.directory / "source.csv"
        output_path = self.directory / "normalized.csv"
        input_path.write_text(
            "start_time,cpu_usage\n1000000,0.2\n2000000,0.4\n3000000,0.9\n",
            encoding="utf-8",
        )

        result = normalize_dataset(
            input_path,
            output_path,
            timestamp_column="start_time",
            value_column="cpu_usage",
            timestamp_unit="microseconds",
            limit=10,
            baseline_normal_samples=2,
        )

        with output_path.open(newline="", encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(rows[0], {"timestamp": "1.0", "value": "0.2"})
        self.assertEqual(result.sample_count, 3)
        self.assertAlmostEqual(result.baseline_value, 0.3)

    def test_normalizer_rejects_out_of_order_input(self):
        input_path = self.directory / "source.csv"
        output_path = self.directory / "normalized.csv"
        input_path.write_text(
            "timestamp,value\n2,0.2\n1,0.4\n", encoding="utf-8"
        )

        with self.assertRaises(ValueError):
            normalize_dataset(
                input_path,
                output_path,
                timestamp_column="timestamp",
                value_column="value",
                timestamp_unit="seconds",
                limit=10,
            )

        self.assertFalse(output_path.exists())


if __name__ == "__main__":
    unittest.main()
