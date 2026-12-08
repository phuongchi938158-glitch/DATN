from collections import Counter
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import csv
import json
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep

from infrastructure.ovs import n6
from mec_orchestrator.adapters.k8s import KubectlAdapter
from mec_orchestrator.adapters.ovs import OvsDbAdapter
from mec_orchestrator.controller import Controller
from mec_orchestrator.experiments import load
from mec_orchestrator.experiments.runner import preflight
from mec_orchestrator.experiments.scenario import smoke_scenario
from mec_orchestrator.policies.base import PolicyConfig

evidence = Path(sys.argv[1])
env = n6.configuration()
ict = timezone(timedelta(hours=7))
mono_base = monotonic()
wall_base = datetime.now(ict)
markers = {}


def iso(value):
    return (wall_base + timedelta(seconds=value - mono_base)).isoformat(timespec="milliseconds")


def mark(event, **data):
    now = monotonic()
    markers[event] = now
    row = {"event": event, "mono": now, "time_ict": iso(now), **data}
    with (evidence / "timeline.jsonl").open("a") as stream:
        stream.write(json.dumps(row) + "\n")
    print(json.dumps(row), flush=True)


class LoggedKubectl(KubectlAdapter):
    def scale(self, expected, desired):
        if (expected, desired) == (2, 1) and "ready_2" in markers:
            sleep(5)
        mark(f"send_{expected}_to_{desired}", expected=expected, desired=desired)
        super().scale(expected, desired)
        mark(f"ack_{desired}")


class LoggedController(Controller):
    def wait_ready(self, desired, wait_seconds):
        state = super().wait_ready(desired, wait_seconds)
        mark(f"ready_{desired}", state=asdict(state))
        return state


k8s = LoggedKubectl(env["KUBE_CONTEXT"])
ovs = OvsDbAdapter(lambda operation, values: n6.helper({**env, **values}, operation, capture=True).stdout)
controller = LoggedController(k8s, ovs)


def inventory(stem):
    for suffix, args in (
        ("pods", ("get", "pods", "-l", "app=mec", "-o", "json")),
        ("endpointslices", ("get", "endpointslices", "-l", "kubernetes.io/service-name=mec", "-o", "json")),
    ):
        (evidence / f"{stem}-{suffix}.json").write_text(k8s.run(*args))


def summarize():
    rows = []
    path = evidence / "load.jsonl"
    if path.exists():
        for line in path.read_text().splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            for record in event.get("requests", []):
                stamp = record.get("started", record["due"])
                phase = "before"
                for key, label in (
                    ("send_1_to_2", "scaling_up"), ("ready_2", "two_ready"),
                    ("send_2_to_1", "restoring"), ("ready_1", "after_restore"),
                ):
                    if stamp >= markers.get(key, float("inf")):
                        phase = label
                rows.append({**record, "stage": phase, "time_ict": iso(stamp)})
    counts = {}
    for row in rows:
        stage = counts.setdefault(row["stage"], {
            "offered": 0, "success": 0, "errors": 0, "timeouts": 0, "pods": Counter(),
        })
        stage["offered"] += 1
        if row.get("status") == 200 and not row.get("error"):
            stage["success"] += 1
            stage["pods"][row["pod_id"]] += 1
        elif row.get("error") == "timeout":
            stage["timeouts"] += 1
        else:
            stage["errors"] += 1
    with (evidence / "requests.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "stage", "time_ict", "due", "started", "ended", "admitted",
            "status", "pod_id", "bytes", "error", "latency_ms",
        ])
        writer.writeheader()
        writer.writerows(rows)
    (evidence / "http-summary.json").write_text(json.dumps(counts, indent=2) + "\n")
    return counts


def main():
    before = None
    ue = None
    error = None
    mark("source", sha=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
         profile=env["KIND_CLUSTER"], offered_rps=2,
         trigger={"policy": "compute", "violation_ratio": 0.4, "allowed": 0.05, "synthetic": True})
    try:
        before, ue = preflight(controller, env)
        mark("baseline", state=asdict(before))
        if before.deployment.desired != 1:
            raise RuntimeError("Baseline must have one MEC replica")
        route = n6.docker("exec", ue, "ip", "-j", "route", "get", env["EDGE_ADDRESS"], capture=True)
        (evidence / "ue-route.json").write_text(route.stdout)
        (evidence / "ue-before.http").write_text(n6.request(ue, env, "/readyz").stdout)
        inventory("before")
        scenario = smoke_scenario()
        scenario = replace(scenario, windows=scenario.windows * 150)
        with load.start(ue, env, scenario, evidence) as messages:
            initial = next(event for event in messages if event["event"] == "window")
            if not all(r.get("status") == 200 and not r.get("error") for r in initial["requests"]):
                raise RuntimeError("UE could not serve all initial HTTP requests")
            mark("load_confirmed", offered=len(initial["requests"]))
            plan = controller.plan("compute", 0.4, PolicyConfig(0.05, 10000))
            if plan.before != before or plan.action.replicas != 2 or plan.action.rate_kbps is not None:
                raise RuntimeError("Expected compute-only 1 to 2 plan on the initial snapshot")
            active, final = controller.apply(plan, 90, restore_after=True)
            mark("apply_return", applied=asdict(active), restored=asdict(final))
            if active.deployment.ready != 2 or active.deployment.ready_endpoints != 2 or final != before:
                raise RuntimeError("Applied or restored snapshot differs from acceptance criteria")
            post_success = 0
            for event in messages:
                if event.get("start", 0) >= markers["ready_1"]:
                    post_success += sum(r.get("status") == 200 and not r.get("error") for r in event["requests"])
                    if post_success >= 4:
                        break
            if post_success < 4:
                raise RuntimeError("Missing successful post-restore HTTP window")
        (evidence / "ue-after.http").write_text(n6.request(ue, env, "/readyz").stdout)
    except (Exception, KeyboardInterrupt) as exc:
        error = f"{type(exc).__name__}: {exc}"
        mark("failure", detail=error)
    finally:
        try:
            final_state = controller.inspect()
            mark("final_snapshot", state=asdict(final_state), matches_initial=before == final_state)
            inventory("final")
        except Exception as exc:
            mark("snapshot_error", detail=str(exc))
            error = error or str(exc)
        counts = summarize()
        expected = {"before", "scaling_up", "two_ready", "restoring", "after_restore"}
        mark("http_summary", stages=counts)
        if not error and (not expected <= counts.keys() or not all(counts[key]["success"] for key in expected)):
            error = "One or more stages lack a successful HTTP request"
            mark("failure", detail=error)
    return 1 if error else 0


raise SystemExit(main())
