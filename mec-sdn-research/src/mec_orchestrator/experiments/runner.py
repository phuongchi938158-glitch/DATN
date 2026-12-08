"""Run, record and restore a single MEC policy trial."""

from dataclasses import asdict
import json
from time import monotonic, sleep

from infrastructure.ovs import n6

from ..adapters.ovs import Policing
from ..controller import Snapshot
from ..policies.base import PolicyConfig
from ..telemetry.collector import Collector, interval_deltas
from . import load, report

WINDOW_FIELDS = (
    "index", "phase", "start", "end", "offered", "admitted", "succeeded",
    "violations", "violation_ratio", "goodput_rps", "response_mbps",
    "p50_ms", "p95_ms", "p99_ms", "errors",
)


class TrialState:
    """Restore only values this trial could have changed."""

    def __init__(self, controller, snapshot, wait_seconds):
        self.controller = controller
        self.snapshot = snapshot
        self.wait = wait_seconds
        self.replica_values = {snapshot.deployment.desired}
        self.policing_values = {snapshot.policing}

    def configure(self, scenario):
        before = self.snapshot
        self.replica_values.add(scenario.initial_replicas)
        self.policing_values.add(scenario.initial_policing)
        if before.deployment.desired != scenario.initial_replicas:
            self.controller.k8s.scale(before.deployment.desired, scenario.initial_replicas)
        if before.policing != scenario.initial_policing:
            self.controller.ovs.apply(before.policing, scenario.initial_policing)
        deployment = self.controller.wait_ready(scenario.initial_replicas, self.wait)
        if not self.controller.ovs.verify(scenario.initial_policing):
            raise RuntimeError("Initial OVS readback differs from scenario")
        return Snapshot(deployment, scenario.initial_policing)

    def remember(self, plan):
        if plan.action.replicas is not None:
            self.replica_values.add(plan.action.replicas)
        if plan.action.rate_kbps is not None:
            self.policing_values.add(Policing(plan.action.rate_kbps, plan.before.policing.burst_kbit))

    def restore(self):
        problems = []
        try:
            current = self.controller.ovs.inspect()
            if current != self.snapshot.policing:
                if current not in self.policing_values:
                    raise RuntimeError("OVS drifted outside trial state")
                self.controller.ovs.restore(current, self.snapshot.policing)
            if not self.controller.ovs.verify(self.snapshot.policing):
                raise RuntimeError("OVS restore could not be verified")
        except Exception as error:
            problems.append(f"OVS: {error}")
        try:
            current = self.controller.k8s.inspect().desired
            expected = self.snapshot.deployment.desired
            if current != expected:
                if current not in self.replica_values:
                    raise RuntimeError("MEC drifted outside trial state")
                self.controller.k8s.scale(current, expected)
            self.controller.wait_ready(expected, self.wait)
        except Exception as error:
            problems.append(f"MEC: {error}")
        if problems:
            raise RuntimeError("; ".join(problems))
        final = self.controller.inspect()
        if final != self.snapshot:
            raise RuntimeError("Lab state differs from the original snapshot after restore")
        return final


def preflight(controller, env):
    snapshot = controller.inspect()
    if not snapshot.deployment.converged:
        raise RuntimeError("MEC has not converged to Ready endpoints")
    n6.kind_endpoint(env)
    ue = n6.named_container("mec-ran", "ue")
    tun, _ = n6.get_tun(ue, env)
    lookup = n6.docker("exec", ue, "ip", "-j", "route", "get", env["EDGE_ADDRESS"], capture=True)
    if json.loads(lookup.stdout)[0]["dev"] != tun:
        raise RuntimeError("UE-to-MEC route must use the PDU TUN")
    response = n6.request(ue, env, "/readyz").stdout
    if not response.startswith("HTTP/1.0 200") or json.loads(response.split("\n\n", 1)[1]) != {"status": "ok"}:
        raise RuntimeError("MEC readiness failed from UE")
    return snapshot, ue


def execute_windows(scenario, messages, controller, state, policy, settings, sustained,
                    wait_seconds, output, windows, actions):
    phase = None
    streak = 0
    last_action = None
    end = None
    for event in messages:
        if event["event"] == "start":
            end = event["end"]
            continue
        index = event["index"]
        expected = scenario.windows[index]
        if index != len(windows) or event["phase"] != expected.phase:
            raise RuntimeError("UE worker emitted an unexpected load window")
        if len(event["requests"]) != expected.seconds * expected.offered_rps:
            raise RuntimeError("UE worker lost offered request records")
        summary = report.summarize(event["requests"], event["end"] - event["start"], scenario.latency_ms)
        row = {key: event[key] for key in ("index", "phase", "start", "end")}
        row.update(summary)
        windows.append(row)
        if phase != row["phase"]:
            phase = row["phase"]
            streak = 0
        if summary["violation_ratio"] > settings.allowed_violation_ratio:
            streak += 1
        else:
            streak = 0
        if state is None or streak < sustained or end is None or monotonic() >= end:
            continue
        if monotonic() > event["end"] + scenario.window_timeout + 2:
            continue
        if last_action is not None:
            if scenario.expected_bottleneck != "dynamic" or monotonic() - last_action < scenario.cooldown_seconds:
                continue
            if event["start"] < last_action:
                continue
        plan = controller.plan(policy, summary["violation_ratio"], settings)
        intent = plan.action
        changed = intent.replicas is not None or intent.rate_kbps is not None
        action = {
            "window": index, "phase": phase, "window_start": row["start"], "window_end": row["end"],
            "started": monotonic(), "changed": changed, "status": "pending" if changed else "held",
            "plan": asdict(plan),
        }
        actions.append(action)
        if changed:
            report.write_json(output / "actions.json", actions)
            try:
                state.remember(plan)
                applied, _ = controller.apply(plan, wait_seconds)
            except (Exception, KeyboardInterrupt) as error:
                action.update(status="failed", error=str(error) or type(error).__name__)
                report.write_json(output / "actions.json", actions)
                raise
            action["observed"] = asdict(applied)
            action["converged"] = monotonic()
            action["status"] = "converged"
        last_action = monotonic()
        streak = 0
        report.write_json(output / "actions.json", actions)
    if len(windows) != len(scenario.windows):
        raise RuntimeError(f"Missing load windows: {len(windows)}/{len(scenario.windows)}")


def trial(scenario, policy, controller, env, output, target, sustained, max_replicas,
          wait_seconds, live):
    output.mkdir()
    settings = PolicyConfig(target, scenario.relax_rate_kbps, max_replicas)
    windows, actions = [], []
    state = None
    metadata = {
        "scenario": scenario.name, "policy": policy, "status": "invalid",
        "settings": asdict(settings), "sustained_windows": sustained,
    }
    try:
        before, ue = preflight(controller, env)
        metadata["before"] = asdict(before)
        metadata["parameters"] = asdict(scenario)
        image = n6.docker_object("image", load.IMAGE)
        metadata["load_worker_image_id"] = image["Id"]
        if live:
            state = TrialState(controller, before, wait_seconds)
            metadata["initial"] = asdict(state.configure(scenario))
            sleep(scenario.cooldown_seconds)
            preflight(controller, env)
        metadata["status"] = "failed"
        interval = 2 if live else 0.75
        with Collector(controller.k8s, env["EDGE_PORT"], output / "telemetry.jsonl", interval), \
                load.start(ue, env, scenario, output) as messages:
            execute_windows(scenario, messages, controller, state, policy, settings, sustained,
                            wait_seconds, output, windows, actions)
        if not live and any(row["succeeded"] != row["offered"] for row in windows):
            raise RuntimeError("Read-only smoke: an offered request did not succeed")
        if not live:
            after = controller.inspect()
            metadata["after"] = asdict(after)
            if after != before:
                raise RuntimeError("Runtime state drifted during read-only smoke")
        metadata["status"] = "complete"
    except (Exception, KeyboardInterrupt) as error:
        metadata["error"] = str(error) or type(error).__name__
    finally:
        if state is not None:
            try:
                # The worker has stopped and all in-flight sockets have been closed.
                try:
                    sleep(scenario.drain_seconds)
                finally:
                    metadata["after_restore"] = asdict(state.restore())
                metadata["restored"] = True
                sleep(scenario.cooldown_seconds)
            except (Exception, KeyboardInterrupt) as error:
                metadata["restored"] = False
                metadata["restore_error"] = str(error) or type(error).__name__
                metadata["status"] = "failed"
        telemetry = output / "telemetry.jsonl"
        if telemetry.exists():
            samples = [json.loads(line) for line in telemetry.read_text().splitlines()]
            deltas = list(interval_deltas(samples))
            report.write_json(output / "intervals.json", deltas)
            metadata["telemetry_samples"] = len(samples)
            metadata["telemetry_errors"] = sum(len(sample["errors"]) for sample in samples)
            metadata.update(report.evidence(scenario, windows, actions, deltas))
            if not live and (not any(s["pods"] for s in samples) or not any("network" in s for s in samples)):
                metadata["status"] = "failed"
                metadata["error"] = "Read-only smoke is missing CPU or OVS telemetry"
        if windows:
            metadata["offered"] = sum(w["offered"] for w in windows)
            metadata["succeeded"] = sum(w["succeeded"] for w in windows)
            metadata["violations"] = sum(w["violations"] for w in windows)
            metadata["violation_ratio"] = metadata["violations"] / metadata["offered"]
            elapsed = sum(w["end"] - w["start"] for w in windows)
            metadata["goodput_rps"] = metadata["succeeded"] / elapsed
            metadata["seconds_above_target"] = sum(
                w["end"] - w["start"] for w in windows if w["violation_ratio"] > target
            )
            metadata["worst_window_p95_ms"] = max(
                (w["p95_ms"] for w in windows if w["p95_ms"] is not None), default=None
            )
        metadata["actions_attempted"] = sum(a["changed"] for a in actions)
        metadata["actions_changed"] = sum(a.get("converged") is not None for a in actions)
        metadata["recovery_seconds"] = report.recovery_seconds(windows, actions, target, sustained)
        metadata.update(report.sla_recovery(windows, target, sustained))
        report.write_csv(output / "windows.csv", windows, WINDOW_FIELDS)
        report.write_json(output / "actions.json", actions)
        report.write_json(output / "trial.json", metadata)
    return metadata
