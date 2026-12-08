import asyncio
from contextlib import nullcontext
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from mec_orchestrator.adapters.k8s import DeploymentState
from mec_orchestrator.adapters.ovs import Policing
from mec_orchestrator.controller import Controller, Snapshot
from mec_orchestrator.experiments.cli import SUMMARY_FIELDS
from mec_orchestrator.experiments.report import recovery_seconds, sla_recovery, summarize, write_csv
from mec_orchestrator.experiments.runner import TrialState, execute_windows, trial
from mec_orchestrator.experiments.scenario import Scenario, Window, load_scenario
from mec_orchestrator.experiments.worker import fetch
from mec_orchestrator.policies.base import PolicyConfig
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

    def test_s1_uses_the_calibrated_compute_only_profile(self):
        path = Path(__file__).resolve().parents[1] / "scenarios/s1_compute.yaml"
        scenario = load_scenario(path)
        self.assertEqual(scenario.latency_ms, 500)
        self.assertEqual(scenario.initial_policing, Policing(0, 0))
        self.assertEqual(scenario.initial_replicas, 1)
        self.assertEqual(len(scenario.windows), 14)
        self.assertTrue(all(w.seconds == 5 and w.offered_rps == 12 and w.iterations == 12000
                            for w in scenario.windows))


def window_rows(*ratios):
    return [
        {"index": i, "phase": "peak", "start": i * 5, "end": (i + 1) * 5, "violation_ratio": ratio}
        for i, ratio in enumerate(ratios)
    ]


class SlaRecoveryTests(unittest.TestCase):
    def test_no_violations_including_ratio_equal_to_target(self):
        result = sla_recovery(window_rows(0, .05), .05)
        self.assertEqual(result["sla_episodes"], [])
        self.assertEqual(result["sla_violation_episodes_by_phase"], {"peak": 0})
        self.assertEqual(result["sla_violation_episodes"], 0)
        self.assertEqual(result["sla_unrecovered_episodes"], 0)
        self.assertIsNone(result["sla_longest_recovery_seconds"])

    def test_trial_ends_before_configured_confirmation(self):
        result = sla_recovery(window_rows(.1, 0, 0), .05, count=3)
        self.assertEqual(result["sla_unrecovered_episodes"], 1)
        episode, = result["sla_episodes"]
        self.assertEqual(episode["status"], "unrecovered")
        self.assertIsNone(episode["recovered_at"])
        self.assertIsNone(episode["duration_seconds"])
        self.assertIsNone(result["sla_longest_recovery_seconds"])

    def test_gap_or_invalid_window_resets_confirmation(self):
        rows = window_rows(.1, 0, None, 0, 0)
        missing = [*rows[:2], *rows[3:]]
        time_gap = [{**row, "index": i} for i, row in enumerate(missing)]
        for windows, recovery_window in ((rows, 4), (missing, 4), (time_gap, 3)):
            with self.subTest(windows=windows):
                episode, = sla_recovery(windows, .05)["sla_episodes"]
                self.assertEqual(episode["recovery_window"], recovery_window)
                self.assertEqual(episode["duration_seconds"], 25)

    def test_phase_transition_ends_open_episode(self):
        rows = window_rows(.1, 0, 0, .1, 0, 0)
        for row in rows[2:]:
            row["phase"] = "low"
        first, second = sla_recovery(rows, .05)["sla_episodes"]
        self.assertEqual((first["phase"], first["status"]), ("peak", "unrecovered"))
        self.assertEqual((second["phase"], second["start_window"], second["recovery_window"]), ("low", 3, 5))

    def test_recovery_from_violation_and_from_convergence_use_different_origins(self):
        rows = window_rows(.1, .1, 0, 0)
        actions = [{"changed": True, "converged": 6, "phase": "peak"}]
        self.assertEqual(sla_recovery(rows, .05)["sla_longest_recovery_seconds"], 20)
        self.assertEqual(recovery_seconds(rows, actions, .05, 2), 14)

    def test_fixed_recovers_multiple_times_with_empty_action_log(self):
        fixture = Path(__file__).parent / "fixtures" / "sla-recovery"
        expected_trial = fixture / "001-fixed"
        with (expected_trial / "windows.csv").open(newline="") as source:
            reader = csv.DictReader(source)
            window_fields = reader.fieldnames
            expected_windows = list(reader)
        scenario = Scenario("fixture", [Window(w["phase"], 5, 4, 0, 32) for w in expected_windows],
                            1, Policing(0, 0), 500, 10000, 1, "dynamic")
        messages = [{"event": "start", "end": int(expected_windows[-1]["end"])}]
        for window in expected_windows:
            requests = [
                {"admitted": True, "status": 200, "latency_ms": 501 if i < int(window["violations"]) else 20,
                 "bytes": 32}
                for i in range(20)
            ]
            messages.append({
                "event": "window", "phase": window["phase"], "requests": requests,
                **{key: int(window[key]) for key in ("index", "start", "end")},
            })
        deployment = DeploymentState(1, 1, 1, 1, 1, 0)
        snapshot = Snapshot(deployment, Policing(0, 0))
        controller = Mock()
        controller.inspect.return_value = snapshot
        controller.wait_ready.return_value = deployment
        controller.k8s.inspect.return_value = deployment
        controller.ovs.inspect.return_value = snapshot.policing
        controller.ovs.verify.return_value = True

        with TemporaryDirectory() as directory, \
                patch("mec_orchestrator.experiments.runner.preflight", return_value=(snapshot, "ue")), \
                patch("mec_orchestrator.experiments.runner.n6.docker_object", return_value={"Id": "fixture"}), \
                patch("mec_orchestrator.experiments.runner.Collector", return_value=nullcontext()), \
                patch("mec_orchestrator.experiments.runner.load.start", return_value=nullcontext(messages)), \
                patch("mec_orchestrator.experiments.runner.sleep"):
            suite = Path(directory)
            output = suite / "001-fixed"
            metadata = trial(scenario, "fixed", controller, {"EDGE_PORT": "mec"}, output, .05, 2, 3, 1, True)
            write_csv(suite / "summary.csv", [{"repetition": 1, **metadata}], SUMMARY_FIELDS)
            controller.plan.assert_not_called()
            for name in ("actions.json", "trial.json"):
                expected = json.loads((expected_trial / name).read_text())
                actual = json.loads((output / name).read_text())
                if name == "trial.json":
                    actual = {key: actual[key] for key in expected}
                self.assertEqual(actual, expected, name)
            with (output / "windows.csv").open(newline="") as source:
                actual_windows = [{key: row[key] for key in window_fields} for row in csv.DictReader(source)]
            self.assertEqual(actual_windows, expected_windows)
            with (fixture / "summary.csv").open(newline="") as source:
                summary = next(csv.DictReader(source))
            with (suite / "summary.csv").open(newline="") as source:
                actual_summary = next(csv.DictReader(source))
            self.assertEqual({key: actual_summary[key] for key in summary}, summary)


class DecisionLogTests(unittest.TestCase):
    def test_decision_log_records_hold_convergence_and_execution_failure(self):
        settings = PolicyConfig(.05, 10000)
        scenario = Scenario("fixture", [Window("peak", 1, 1, 0, 32)], 1,
                            Policing(4000, 400), 500, 10000, 1, "dynamic")
        before = Snapshot(DeploymentState(1, 1, 1, 1, 1, 0), scenario.initial_policing)
        after = Snapshot(DeploymentState(2, 2, 2, 2, 2, 0), Policing(10000, 400))
        planner = Controller(Mock(), Mock())
        planner.inspect = Mock(return_value=before)
        messages = [
            {"event": "start", "end": 10},
            {"event": "window", "index": 0, "phase": "peak", "start": 0, "end": 1,
             "requests": [{"admitted": False, "error": "scheduler_late"}]},
        ]
        for policy, status in (("fixed", "held"), ("joint", "converged"), ("joint", "failed")):
            with self.subTest(status=status), TemporaryDirectory() as directory, \
                    patch("mec_orchestrator.experiments.runner.monotonic", return_value=2):
                controller = Mock(plan=planner.plan)
                controller.apply.return_value = (after, after)
                output = Path(directory)
                if status == "failed":
                    controller.apply.side_effect = RuntimeError("OVS readback failed")
                context = (
                    self.assertRaisesRegex(RuntimeError, "OVS readback failed") if status == "failed" else nullcontext()
                )
                actions = []
                with context:
                    execute_windows(scenario, messages, controller, Mock(), policy, settings, 1, 1, output, [], actions)
                self.assertEqual(json.loads((output / "actions.json").read_text()), actions)
                record, = actions
                self.assertEqual(record["status"], status)
                self.assertEqual((record["window"], record["phase"], record["window_start"], record["window_end"]),
                                 (0, "peak", 0, 1))
                self.assertEqual(record["plan"]["observation"], {"violation_ratio": 1, "replicas": 1, "rate_kbps": 4000})
                self.assertTrue(record["plan"]["action"]["reason"])
                if status == "held":
                    controller.apply.assert_not_called()
                elif status == "converged":
                    self.assertEqual(record["converged"], 2)
                    self.assertEqual(record["observed"]["deployment"]["desired"], 2)
                else:
                    self.assertEqual(record["error"], "OVS readback failed")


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
