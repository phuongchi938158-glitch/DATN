"""Run the Issue 2 actuator test from the root of the pinned source tree."""

from collections import Counter
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import csv
import json
import re
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep

from infrastructure.ovs import n6
from mec_orchestrator.adapters.k8s import KubectlAdapter
from mec_orchestrator.adapters.ovs import OvsDbAdapter, Policing
from mec_orchestrator.controller import Controller
from mec_orchestrator.experiments import load
from mec_orchestrator.experiments.runner import TrialState, preflight
from mec_orchestrator.experiments.scenario import load_scenario
from mec_orchestrator.policies.base import PolicyConfig

output = Path(sys.argv[1])
env = n6.configuration()
port = env["EDGE_PORT"]
scenario = load_scenario(Path("scenarios/s2_network.yaml"))
low = scenario.initial_policing
target = Policing(scenario.relax_rate_kbps, low.burst_kbit)
k8s = KubectlAdapter(env["KUBE_CONTEXT"])
wall = datetime.now(timezone(timedelta(hours=7)))
clock = monotonic()
marks = {}
samples = {}


def timestamp(current):
    return (wall + timedelta(seconds=current - clock)).isoformat(timespec="milliseconds")


def mark(event, **data):
    now = monotonic()
    marks[event] = now
    with (output / "timeline.jsonl").open("a") as stream:
        print(json.dumps(dict(event=event, mono=now, time_ict=timestamp(now), **data)), file=stream)
    print(event, data, flush=True)


def ovs_call(operation, settings):
    return n6.helper({**env, **settings}, operation, capture=True).stdout


class ObservedOvs(OvsDbAdapter):
    def apply(self, expected, desired):
        mark(f"send_{expected.rate_kbps}_to_{desired.rate_kbps}", expected=asdict(expected),
             desired=asdict(desired))
        super().apply(expected, desired)
        mark(f"ack_{desired.rate_kbps}")


ovs = ObservedOvs(ovs_call)


def tc_sample(name, expected, *, wait=True):
    deadline = monotonic() + (5 if wait else 0)
    while True:
        raw = n6.command("tc", "-j", "-s", "filter", "show", "dev", port, "ingress",
                         capture=True).stdout
        now = monotonic()
        filters = json.loads(raw)
        police = [action for rule in filters for action in rule.get("options", {}).get("actions", [])
                  if action.get("kind") == "police"]
        action = police[0] if len(police) == 1 else {}
        stats = action.get("stats", {})
        rendered = n6.command("tc", "-s", "filter", "show", "dev", port, "ingress",
                              capture=True).stdout
        values = re.findall(r"police \S+ rate (\S+) burst (\S+)", rendered)
        expected_values = [(f"{expected.rate_kbps // 1000}Mbit", f"{expected.burst_kbit // 8}Kb")]
        matches = (not police and not values if expected.rate_kbps == 0 else
                   len(police) == 1 and values == expected_values)
        if matches or now >= deadline:
            break
        sleep(0.1)
    samples[name] = dict(mono=now, ifindex=int((Path("/sys/class/net") / port / "ifindex").read_text()),
                         action_index=action.get("index"), drops=stats.get("drops"),
                         matches=matches)
    (output / f"{name}.tc.json").write_text(raw)
    (output / f"{name}.tc.txt").write_text(rendered)
    mark(name, port=port, expected=asdict(expected), observed=samples[name], tc_text_values=values)
    if not matches:
        raise RuntimeError(f"{name}: tc on {port} did not match {expected}")


class ObservedController(Controller):
    def wait_ready(self, desired, wait_seconds):
        deployment = super().wait_ready(desired, wait_seconds)
        if f"ack_{target.rate_kbps}" in marks and "ready_target" not in marks:
            observed = self.ovs.inspect()
            mark("target_snapshot", deployment=asdict(deployment), policing=asdict(observed))
            if observed != target:
                raise RuntimeError("Target OVSDB readback differs from plan")
            tc_sample("ready_target", target)
            sleep(8)
            tc_sample("end_target", target)
        return deployment


controller = ObservedController(k8s, ovs)


def drops(first, last):
    a, b = samples.get(first, {}), samples.get(last, {})
    if (a.get("matches") and b.get("matches") and a.get("ifindex") == b.get("ifindex")
            and a.get("action_index") == b.get("action_index") and a.get("action_index") is not None
            and type(a.get("drops")) is int and type(b.get("drops")) is int and b["drops"] >= a["drops"]):
        return b["drops"] - a["drops"]
    return None


def summarize():
    events = [json.loads(line) for line in (output / "load.jsonl").read_text().splitlines()]
    start, end = events[0]["started"], events[0]["end"]
    bounds = [
        ("low_before", start, samples["end_low"]["mono"], drops("ready_low", "end_low")),
        ("apply_transition", samples["end_low"]["mono"], samples["ready_target"]["mono"], None),
        ("target", samples["ready_target"]["mono"], samples["end_target"]["mono"],
         drops("ready_target", "end_target")),
        ("restore_transition", samples["end_target"]["mono"], samples["ready_low_again"]["mono"], None),
        ("low_after", samples["ready_low_again"]["mono"], end,
         drops("ready_low_again", "end_low_again")),
    ]
    rows = [r for event in events[1:] for r in event["requests"]]
    assert len(rows) == sum(w.seconds * w.offered_rps for w in scenario.windows)
    report = {}
    for name, begin, stop, delta in bounds:
        group = [r for r in rows if begin <= r["due"] < stop]
        ok = [r for r in group if r.get("status") == 200 and not r.get("error")]
        failures = Counter(r.get("error") or "unexpected_status" for r in group if r not in ok)
        report[name] = dict(offered=len(group), success=len(ok), timeouts=failures.pop("timeout", 0),
                            errors=dict(failures), seconds=stop-begin, drop_delta=delta,
                            response_mbps=8 * sum(r["bytes"] for r in ok) / (stop-begin) / 1e6,
                            pods=dict(Counter(r["pod_id"] for r in ok)))
        for row in group:
            row.update(stage=name, time_ict=timestamp(row.get("started", row["due"])))
    assert all("stage" in row for row in rows)
    with (output / "requests.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, ["stage", "time_ict", "due", "admitted", "started",
                                         "ended", "status", "pod_id", "bytes", "error", "latency_ms"])
        writer.writeheader()
        writer.writerows(rows)
    (output / "http-summary.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


def main():
    trial = None
    watcher = None
    log = None
    failed = False
    try:
        before, ue = preflight(controller, env)
        mark("original_snapshot", state=asdict(before))
        if before.deployment.desired != scenario.initial_replicas:
            raise RuntimeError("Original MEC replicas differ from S2")
        (output / "ue-route.json").write_text(n6.docker(
            "exec", ue, "ip", "-j", "route", "get", env["EDGE_ADDRESS"], capture=True
        ).stdout)
        (output / "ue-before.http").write_text(n6.request(ue, env, "/readyz").stdout)
        tc_sample("original_tc", before.policing)
        log = (output / "deployment-watch.log").open("w")
        watcher = subprocess.Popen(
            ["kubectl", "--context", env["KUBE_CONTEXT"], "-n", "mec", "get", "deployment", "mec",
             "--watch", "-o", "custom-columns=GEN:.metadata.generation,DESIRED:.spec.replicas,READY:.status.readyReplicas"],
            stdout=log, stderr=subprocess.STDOUT, text=True,
        )
        trial = TrialState(controller, before, 45)
        baseline = trial.configure(scenario)
        mark("trial_snapshot", state=asdict(baseline))
        tc_sample("ready_low", low)
        with load.start(ue, env, scenario, output) as messages:
            start = next(messages)
            mark("worker_schedule", schedule=start)
            first = next(messages)
            if first["event"] != "window":
                raise RuntimeError("Worker has no baseline load window")
            plan = controller.plan("network", 0.4, PolicyConfig(0.05, scenario.relax_rate_kbps))
            mark("plan", plan=asdict(plan), synthetic_input=True)
            if plan.before != baseline or plan.action.replicas is not None or plan.action.rate_kbps != target.rate_kbps:
                raise RuntimeError("Expected a network-only plan")
            trial.remember(plan)
            tc_sample("end_low", low)
            active, final = controller.apply(plan, 45, restore_after=True)
            mark("restore_snapshot", applied=asdict(active), restored=asdict(final))
            if active.deployment != before.deployment or active.policing != target or final != baseline:
                raise RuntimeError("Apply or restore snapshot violates acceptance criteria")
            tc_sample("ready_low_again", low)
            for event in messages:
                mark("worker_window", index=event["index"], offered=len(event["requests"]))
            tc_sample("end_low_again", low)
            mark("http_summary", stages=summarize())
    except (Exception, KeyboardInterrupt) as exc:
        failed = True
        mark("failure", detail=repr(exc))
    finally:
        try:
            if trial is not None:
                final = trial.restore()
                mark("lab_restored", state=asdict(final))
                tc_sample("cleanup_tc", final.policing)
                http = n6.request(ue, env, "/readyz").stdout
                (output / "ue-after.http").write_text(http)
                if not http.startswith("HTTP/1.0 200"):
                    raise RuntimeError("Post-cleanup readiness failed from UE")
            else:
                mark("final_snapshot_without_mutation", state=asdict(controller.inspect()))
        except Exception as exc:
            failed = True
            mark("cleanup_failure", detail=repr(exc))
            try:
                mark("final_snapshot_after_failure", state=asdict(controller.inspect()))
            except Exception as inspect_error:
                mark("inspect_failure", detail=repr(inspect_error))
        if watcher is not None:
            stopped_early = watcher.poll() is not None
            watcher.terminate()
            watcher.wait(timeout=5)
            log.close()
            if stopped_early:
                failed = True
                mark("failure", detail="Deployment watcher exited early")
    return int(failed)


raise SystemExit(main())
