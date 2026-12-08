import asyncio
from pathlib import Path
import unittest
from unittest.mock import Mock

from mec_orchestrator.adapters.k8s import DeploymentState
from mec_orchestrator.adapters.ovs import Policing
from mec_orchestrator.controller import Snapshot
from mec_orchestrator.experiments.report import recovery_seconds, summarize
from mec_orchestrator.experiments.runner import TrialState
from mec_orchestrator.experiments.scenario import load_scenario
from mec_orchestrator.experiments.worker import fetch
from mec_orchestrator.telemetry.collector import interval_deltas


class ExperimentMetricsTests(unittest.TestCase):
    def test_offered_denominator_counts_rejected_and_failed_requests(self):
        s = summarize([
            {"admitted": True, "status": 200, "latency_ms": 20, "bytes": 140},
            {"admitted": True, "status": 200, "latency_ms": 501, "bytes": 120},
            {"admitted": False, "error": "scheduler_late"},
            {"admitted": True, "status": 503, "error": "http_status"},
        ], 2, 500)
        self.assertEqual((s["offered"], s["admitted"], s["succeeded"]), (4, 3, 2))
        self.assertEqual(s["violation_ratio"], 0.75)
        self.assertEqual(s["p95_ms"], 501)
        self.assertEqual(s["errors"], {"http_status": 1, "scheduler_late": 1})

    def test_recovery_requires_continuous_phase_after_convergence(self):
        actions = [{"changed": True, "converged": 3, "phase": "high"}]
        rows = [
            {"start": 2, "end": 4, "violation_ratio": 0, "phase": "high"},
            {"start": 4, "end": 6, "violation_ratio": 0, "phase": "high"},
            {"start": 6, "end": 8, "violation_ratio": 0, "phase": "low"},
        ]
        self.assertIsNone(recovery_seconds(rows, actions, .05, 2))
        rows[-1]["phase"] = "high"
        self.assertEqual(recovery_seconds(rows, actions, .05, 2), 5)

    def test_s1_preserves_documented_historical_settings(self):
        path = Path(__file__).resolve().parents[1] / "scenarios/s1_compute.yaml"
        scenario = load_scenario(path)
        self.assertEqual(scenario.latency_ms, 500)
        self.assertEqual(scenario.initial_policing, Policing(0, 0))
        self.assertEqual(scenario.initial_replicas, 1)
        self.assertTrue(all(w.offered_rps == 24 and w.iterations == 75000 for w in scenario.windows))


class TelemetryTests(unittest.TestCase):
    def test_resets_and_replaced_interfaces_do_not_create_counter_deltas(self):
        def sample(time, cpu, index):
            counters = {key: cpu for key in ("usage_usec", "nr_periods", "nr_throttled", "throttled_usec")}
            return {
                "end": time, "pods": {"pod/container": {"cpu": counters, "ready": True, "limits": {"cpu": "500m"}}},
                "network": {"interface_index": index, "rx_packets": cpu, "rx_bytes": cpu,
                            "tx_packets": cpu, "tx_bytes": cpu, "police_drops": cpu},
            }

        first, second = interval_deltas([sample(1, 3, 7), sample(2, 8, 7), sample(3, 2, 9)])
        self.assertEqual(first["cpu"]["pod/container"]["nr_throttled"], 5)
        self.assertEqual(first["policer"]["police_drops"], 5)
        self.assertEqual(second["cpu"], {})
        self.assertIsNone(second["traffic"])
        self.assertIsNone(second["policer"])


class RestoreTests(unittest.TestCase):
    def test_baseline_configuration_can_be_reverted(self):
        original = DeploymentState(2, 2, 2, 2, 2, 0)
        initial = DeploymentState(1, 1, 1, 1, 1, 0)
        initial_policing = Policing(4000, 400)
        snapshot = Snapshot(original, Policing(0, 0))
        controller = Mock()
        controller.wait_ready.side_effect = [initial, original]
        controller.k8s.inspect.return_value = initial
        controller.ovs.inspect.return_value = initial_policing
        controller.ovs.verify.return_value = True
        controller.inspect.return_value = snapshot
        state = TrialState(controller, snapshot, 1)
        path = Path(__file__).resolve().parents[1] / "scenarios/s2_network.yaml"
        self.assertEqual(state.configure(load_scenario(path)), Snapshot(initial, initial_policing))
        self.assertEqual(state.restore(), snapshot)
        controller.ovs.apply.assert_called_once_with(snapshot.policing, initial_policing)
        controller.ovs.restore.assert_called_once_with(initial_policing, snapshot.policing)

    def test_restore_does_not_overwrite_external_drift(self):
        deployment = DeploymentState(1, 1, 1, 1, 1, 0)
        controller = Mock()
        controller.ovs.inspect.return_value = Policing(200, 50)
        controller.k8s.inspect.return_value = deployment
        trial = TrialState(controller, Snapshot(deployment, Policing(0, 0)), 1)
        with self.assertRaisesRegex(RuntimeError, "OVS drifted"):
            trial.restore()
        controller.ovs.restore.assert_not_called()
        controller.k8s.scale.assert_not_called()


class WorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_truncated_response_is_not_counted_as_success(self):
        async def truncated(reader, writer):
            await reader.readuntil(b"\r\n\r\n")
            writer.write(b'HTTP/1.0 200 OK\r\nContent-Length: 100\r\n\r\n{"pod_id":"mec"}')
            await writer.drain()
            writer.close()

        async with await asyncio.start_server(truncated, "127.0.0.1", 0) as server:
            host, port = server.sockets[0].getsockname()
            result = await fetch(host, port, "/work", 1)
        self.assertEqual(result["error"], "invalid_response")
