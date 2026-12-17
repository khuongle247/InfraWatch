import csv
import json
import tempfile
import threading
import time
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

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
        path = self.write_csv(
            "timestamp,cpu_usage,memory_usage\n"
            "100,0.2,100\n"
            "110,0.8,200\n"
        )
        replay = ReplaySeries.from_csv(path, speed=2, started_at=50)

        before_next_sample = replay.current(now=54)
        at_last_sample = replay.current(now=55)

        self.assertEqual(before_next_sample.sample.cpu_usage, 0.2)
        self.assertEqual(before_next_sample.sample.memory_usage, 100)
        self.assertFalse(before_next_sample.eof)
        self.assertEqual(at_last_sample.sample.cpu_usage, 0.8)
        self.assertEqual(at_last_sample.sample.memory_usage, 200)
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
        self.baseline_path = self.directory / "baseline.csv"
        self.baseline_path.write_text(
            "timestamp,cpu_usage,memory_usage,log_anomaly_count\n"
            "100,0.35,128,0\n",
            encoding="utf-8",
        )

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

    def post(self, url, payload):
        request = Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=2) as response:
                return response.status, response.read().decode("utf-8")
        except HTTPError as error:
            try:
                return error.code, error.read().decode("utf-8")
            finally:
                error.close()

    def test_baseline_metrics_are_stable_and_health_identifies_role(self):
        disk_file = self.directory / "pressure.bin"
        disk_file.write_bytes(b"test-data")
        service = load_service(
            {
                "NODE_ID": "cloud-instance-02",
                "SIMULATION_ROLE": "baseline",
                "SIMULATION_DATA_FILE": str(self.baseline_path),
                "SIMULATION_PROFILE": "cloud_instance",
                "SIMULATION_DISK_PRESSURE_FILE": str(disk_file),
            }
        )
        base_url = self.start_server(service)

        first_status, health_body = self.request(f"{base_url}/health")
        _, first_metrics = self.request(f"{base_url}/metrics")
        disk_file.unlink()
        _, second_metrics = self.request(f"{base_url}/metrics")

        self.assertEqual(first_status, 200)
        self.assertEqual(json.loads(health_body)["role"], "baseline")
        self.assertIn("infrawatch_simulation_workload_cpu_usage 0.35", first_metrics)
        self.assertIn(
            "infrawatch_simulation_workload_memory_usage 128", first_metrics
        )
        self.assertIn("infrawatch_simulation_workload_cpu_usage 0.35", second_metrics)
        self.assertNotIn("infrawatch_simulation_workload_value", first_metrics)
        self.assertNotIn("infrawatch_simulation_workload_cpu_gcu", first_metrics)
        self.assertNotIn("infrawatch_simulation_workload_memory_bytes", first_metrics)
        self.assertIn(
            'infrawatch_simulation_entity_available{entity_type="cloud_instance",scenario="healthy",fault_domain="none"} 1',
            first_metrics,
        )
        self.assertIn(
            'infrawatch_simulation_scenario_info{entity_type="cloud_instance",scenario="healthy",fault_domain="none"} 1',
            first_metrics,
        )
        self.assertIn("infrawatch_simulation_disk_pressure_bytes 9", first_metrics)
        self.assertIn("infrawatch_simulation_disk_pressure_bytes 0", second_metrics)

    def test_replay_exports_google_cpu_memory_and_composite_dataset_fields(self):
        data_file = self.directory / "trace.csv"
        data_file.write_text(
            "timestamp,cpu_usage,memory_usage,nab_disk_write_bytes_peak,"
            "log_error_count,http_latency_seconds\n"
            "300,3551.5,1024,5000,2,0.25\n",
            encoding="utf-8",
        )
        service = load_service(
            {
                "NODE_ID": "dc-node-01",
                "SIMULATION_ROLE": "replay",
                "SIMULATION_PROFILE": "dc_node",
                "SIMULATION_DATA_FILE": str(data_file),
            }
        )

        metrics = service.render_metrics()

        self.assertIn(
            "infrawatch_simulation_workload_cpu_usage 3551.5", metrics
        )
        self.assertIn(
            "infrawatch_simulation_workload_memory_usage 1024", metrics
        )
        self.assertIn(
            "infrawatch_simulation_nab_disk_write_bytes_peak 5000", metrics
        )
        self.assertIn(
            "infrawatch_simulation_loghub_error_count 2", metrics
        )
        self.assertIn(
            "infrawatch_simulation_loghub_http_latency_seconds 0.25", metrics
        )

    def test_replay_omits_optional_metric_when_sample_value_is_blank(self):
        data_file = self.directory / "trace.csv"
        data_file.write_text(
            "timestamp,cpu_usage,http_latency_seconds\n300,3551.5,\n",
            encoding="utf-8",
        )
        service = load_service(
            {
                "NODE_ID": "cloud-instance-01",
                "SIMULATION_ROLE": "replay",
                "SIMULATION_PROFILE": "cloud_instance",
                "SIMULATION_DATA_FILE": str(data_file),
            }
        )

        self.assertNotIn(
            "infrawatch_simulation_loghub_http_latency_seconds ",
            service.render_metrics(),
        )

    def test_workload_fault_overlay_is_bounded_exclusive_and_auto_expires(self):
        data_file = self.directory / "trace.csv"
        data_file.write_text(
            "timestamp,cpu_usage,memory_usage,log_error_count\n"
            "300,10,20,0\n"
            "600,20,40,0\n",
            encoding="utf-8",
        )
        service = load_service(
            {
                "NODE_ID": "cloud-instance-02",
                "SIMULATION_ROLE": "baseline",
                "SIMULATION_PROFILE": "cloud_instance",
                "SIMULATION_DATA_FILE": str(data_file),
            }
        )

        service.start_fault("cpu", 15)
        faulted = service.snapshot()

        self.assertGreater(faulted.cpu_usage, 20)
        self.assertEqual(faulted.memory_usage, 30)
        self.assertEqual(service.health_payload()["workload_fault"], "cpu")
        self.assertIn(
            "infrawatch_simulation_workload_cpu_usage "
            f"{faulted.cpu_usage:.12g}",
            service.render_metrics(),
        )
        with self.assertRaisesRegex(ValueError, "already active"):
            service.start_fault("memory", 15)
        recovered = service.snapshot(now=time.monotonic() + 16)
        self.assertEqual(recovered.cpu_usage, 15)
        self.assertEqual(recovered.memory_usage, 30)

    def test_fault_control_endpoint_accepts_loopback_and_rejects_invalid_modes(self):
        service = load_service(
            {
                "NODE_ID": "cloud-instance-02",
                "SIMULATION_ROLE": "baseline",
                "SIMULATION_PROFILE": "cloud_instance",
                "SIMULATION_DATA_FILE": str(self.baseline_path),
            }
        )
        base_url = self.start_server(service)

        status, response_body = self.post(
            f"{base_url}/control/fault",
            {"mode": "cpu", "duration_seconds": 30},
        )
        invalid_status, invalid_body = self.post(
            f"{base_url}/control/fault",
            {"mode": "log_fatal", "duration_seconds": 30},
        )
        stopped_status, stopped_body = self.post(
            f"{base_url}/control/fault/stop", {},
        )

        self.assertEqual(status, 202)
        self.assertEqual(json.loads(response_body)["mode"], "cpu")
        self.assertEqual(invalid_status, 400)
        self.assertIn("not valid", json.loads(invalid_body)["error"])
        self.assertEqual(stopped_status, 200)
        self.assertTrue(json.loads(stopped_body)["stopped"])

    def test_unavailable_cloud_entity_keeps_exporter_healthy(self):
        service = load_service(
            {
                "NODE_ID": "cloud-instance-01",
                "SIMULATION_ROLE": "baseline",
                "SIMULATION_DATA_FILE": str(self.baseline_path),
                "SIMULATION_PROFILE": "cloud_instance",
                "SIMULATION_SCENARIO": "instance-unavailable",
            }
        )
        base_url = self.start_server(service)

        health_status, health_body = self.request(f"{base_url}/health")
        metrics_status, metrics = self.request(f"{base_url}/metrics")

        self.assertEqual(health_status, 200)
        self.assertEqual(json.loads(health_body)["status"], "ok")
        self.assertEqual(metrics_status, 200)
        self.assertIn(
            'infrawatch_simulation_entity_available{entity_type="cloud_instance",scenario="instance-unavailable",fault_domain="instance"} 0',
            metrics,
        )
        self.assertIn(
            'infrawatch_simulation_scenario_info{entity_type="cloud_instance",scenario="instance-unavailable",fault_domain="instance"} 1',
            metrics,
        )
        self.assertIn("infrawatch_simulation_up 1", metrics)
        self.assertIn("infrawatch_simulation_workload_cpu_usage 0.35", metrics)

    def test_disk_pressure_metric_is_zero_without_test_file(self):
        service = load_service(
            {
                "NODE_ID": "dc-node-01",
                "SIMULATION_ROLE": "baseline",
                "SIMULATION_DATA_FILE": str(self.baseline_path),
                "SIMULATION_PROFILE": "dc_node",
                "SIMULATION_DISK_PRESSURE_FILE": str(self.directory / "not-created.bin"),
            }
        )

        self.assertIn(
            "infrawatch_simulation_disk_pressure_bytes 0",
            service.render_metrics(),
        )

    def test_unavailable_dc_entity_keeps_exporter_healthy(self):
        service = load_service(
            {
                "NODE_ID": "dc-node-01",
                "SIMULATION_ROLE": "baseline",
                "SIMULATION_DATA_FILE": str(self.baseline_path),
                "SIMULATION_PROFILE": "dc_node",
                "SIMULATION_SCENARIO": "node-unavailable",
            }
        )

        metrics = service.render_metrics()

        self.assertIn(
            'infrawatch_simulation_entity_available{entity_type="dc_node",scenario="node-unavailable",fault_domain="node"} 0',
            metrics,
        )
        self.assertIn("infrawatch_simulation_up 1", metrics)

    def test_cloud_zone_fault_affects_matching_zone_only(self):
        matching = load_service(
            {
                "NODE_ID": "cloud-instance-01",
                "SIMULATION_ROLE": "baseline",
                "SIMULATION_DATA_FILE": str(self.baseline_path),
                "SIMULATION_PROFILE": "cloud_instance",
                "SIMULATION_ZONE": "lab-zone-01",
                "SIMULATION_UNAVAILABLE_ZONE": "lab-zone-01",
            }
        )
        unaffected = load_service(
            {
                "NODE_ID": "cloud-instance-02",
                "SIMULATION_ROLE": "baseline",
                "SIMULATION_DATA_FILE": str(self.baseline_path),
                "SIMULATION_PROFILE": "cloud_instance",
                "SIMULATION_ZONE": "lab-zone-02",
                "SIMULATION_UNAVAILABLE_ZONE": "lab-zone-01",
            }
        )

        self.assertFalse(matching.entity_available)
        self.assertIn(
            'infrawatch_simulation_entity_available{entity_type="cloud_instance",scenario="zone-unavailable",fault_domain="zone"} 0',
            matching.render_metrics(),
        )
        self.assertTrue(unaffected.entity_available)
        self.assertIn(
            'infrawatch_simulation_entity_available{entity_type="cloud_instance",scenario="healthy",fault_domain="none"} 1',
            unaffected.render_metrics(),
        )

    def test_dc_rack_fault_affects_matching_rack_only(self):
        matching = load_service(
            {
                "NODE_ID": "dc-node-01",
                "SIMULATION_ROLE": "baseline",
                "SIMULATION_DATA_FILE": str(self.baseline_path),
                "SIMULATION_PROFILE": "dc_node",
                "SIMULATION_RACK": "lab-rack-01",
                "SIMULATION_UNAVAILABLE_RACK": "lab-rack-01",
            }
        )
        unaffected = load_service(
            {
                "NODE_ID": "dc-node-02",
                "SIMULATION_ROLE": "baseline",
                "SIMULATION_DATA_FILE": str(self.baseline_path),
                "SIMULATION_PROFILE": "dc_node",
                "SIMULATION_RACK": "lab-rack-02",
                "SIMULATION_UNAVAILABLE_RACK": "lab-rack-01",
            }
        )

        self.assertFalse(matching.entity_available)
        self.assertIn(
            'infrawatch_simulation_entity_available{entity_type="dc_node",scenario="rack-unavailable",fault_domain="rack"} 0',
            matching.render_metrics(),
        )
        self.assertTrue(unaffected.entity_available)
        self.assertIn(
            'infrawatch_simulation_entity_available{entity_type="dc_node",scenario="healthy",fault_domain="none"} 1',
            unaffected.render_metrics(),
        )

    def test_profile_rejects_mismatched_scenario(self):
        with self.assertLogs(level="ERROR"):
            service = load_service(
                {
                    "NODE_ID": "cloud-instance-01",
                    "SIMULATION_ROLE": "baseline",
                    "SIMULATION_DATA_FILE": str(self.baseline_path),
                    "SIMULATION_PROFILE": "cloud_instance",
                    "SIMULATION_SCENARIO": "node-unavailable",
                }
            )

        self.assertFalse(service.available)
        self.assertIn("not valid for profile", service.error)

    def test_missing_replay_data_is_reported_as_unhealthy(self):
        with self.assertLogs(level="ERROR"):
            service = load_service(
                {
                    "NODE_ID": "cloud-instance-01",
                    "SIMULATION_ROLE": "replay",
                    "SIMULATION_DATA_FILE": str(self.directory / "missing.csv"),
                    "SIMULATION_PROFILE": "cloud_instance",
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
                {
                    "NODE_ID": "dc-node-02",
                    "SIMULATION_ROLE": "baseline",
                    "SIMULATION_PROFILE": "dc_node",
                }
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
                "SIMULATION_DATA_FILE": str(self.baseline_path),
                "SIMULATION_PROFILE": "cloud_instance",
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
            "start_time,cpu_usage,memory_usage\n"
            "1000000,0.2,100\n"
            "2000000,0.4,300\n"
            "3000000,0.9,800\n",
            encoding="utf-8",
        )

        result = normalize_dataset(
            input_path,
            output_path,
            timestamp_column="start_time",
            value_column="cpu_usage",
            timestamp_unit="microseconds",
            additional_value_columns=("memory_usage",),
            limit=10,
            baseline_normal_samples=2,
        )

        with output_path.open(newline="", encoding="utf-8") as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(
            rows[0],
            {"timestamp": "1.0", "cpu_usage": "0.2", "memory_usage": "100.0"},
        )
        self.assertEqual(result.sample_count, 3)
        self.assertAlmostEqual(result.baseline_value, 0.3)
        self.assertEqual(result.additional_baseline_values["memory_usage"], 200)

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
