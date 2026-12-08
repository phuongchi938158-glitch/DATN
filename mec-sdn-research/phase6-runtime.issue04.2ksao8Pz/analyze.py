"""Evaluate pilot windows using the runner's request and telemetry outputs."""

from ast import literal_eval
from collections import Counter
import csv
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])


def read(path):
    return json.loads(path.read_text())


def window_pairs(windows, threshold, *, good):
    selected = []
    for a, b in zip(windows, windows[1:]):
        if a["phase"] != b["phase"] or b["index"] != a["index"] + 1:
            continue
        if all(row["admitted"] == row["offered"] and ((row["ratio"] <= threshold) == good)
               for row in (a, b)):
            selected.append([a["index"], b["index"]])
    return selected


def telemetry(intervals, start, end):
    valid = [i for i in intervals if start <= i["start"] < i["end"] <= end]
    cpu = [c for i in valid for c in i["cpu"].values()]
    periods = sum(c["nr_periods"] for c in cpu)
    throttled = sum(c["nr_throttled"] for c in cpu)
    policer = [i for i in valid if i["policer"] is not None]
    return {
        "cpu_periods": periods, "cpu_throttled": throttled,
        "cpu_throttled_ratio": throttled / periods if periods else None,
        "police_drops": sum(i["policer"]["police_drops"] for i in policer) if policer else None,
        "police_seconds": sum(i["end"]-i["start"] for i in policer),
        "cpu_seconds": sum(i["end"]-i["start"] for i in valid if i["cpu"]),
        "sampled_ready_replica_counts": sorted({i["ready_replicas"] for i in valid}),
    }


def summarize(path):
    trial = read(path / "trial.json")
    fields = {"index": int, "start": float, "end": float, "offered": int, "admitted": int,
              "succeeded": int, "violation_ratio": float, "goodput_rps": float,
              "p95_ms": float, "response_mbps": float}
    windows = []
    for row in csv.DictReader((path / "windows.csv").open()):
        parsed = {key: cast(row[key]) if row[key] else None for key, cast in fields.items()}
        parsed["phase"] = row["phase"]
        parsed["ratio"] = parsed.pop("violation_ratio")
        parsed["errors"] = literal_eval(row["errors"])
        windows.append(parsed)
    deltas = read(path / "intervals.json")
    actions = read(path / "actions.json")
    groups = {}
    limit = trial["settings"]["allowed_violation_ratio"]
    for phase in dict.fromkeys(w["phase"] for w in windows):
        batch = [w for w in windows if w["phase"] == phase]
        errors = Counter()
        for w in batch:
            errors.update(w["errors"])
        begin, end = batch[0]["start"], batch[-1]["end"]
        converged = [a["converged"] for a in actions if a["phase"] == phase and "converged" in a]
        after = [w for w in batch if converged and w["start"] >= converged[0]]
        groups[phase] = {
            "windows": batch, "offered": sum(w["offered"] for w in batch),
            "admitted": sum(w["admitted"] for w in batch),
            "ok": sum(w["succeeded"] for w in batch), "errors": errors,
            "bad_pairs": window_pairs(batch, limit, good=False),
            "good_pairs": window_pairs(batch, limit, good=True),
            "good_pairs_after_first_action": window_pairs(after, limit, good=True),
            "telemetry": telemetry(deltas, begin, end),
            "after_first_action_telemetry": telemetry(deltas, converged[0], end) if converged else None,
        }
    result = {key: trial.get(key) for key in
              ["status", "restored", "before", "initial", "after_restore", "telemetry_errors",
               "sla_episodes", "recovery_seconds", "violation_ratio", "worst_window_p95_ms"]}
    return {**result, "actions": actions, "phases": groups}


results = {path.parents[2].name: summarize(path.parent)
           for path in sorted(root.glob("*/run/001-*/trial.json"))}
(root / "analysis.json").write_text(json.dumps(results, indent=2) + "\n")
for name, result in results.items():
    print(name, result["status"], result["restored"], "recovery=", result["recovery_seconds"])
    for phase, metrics in result["phases"].items():
        t = metrics["telemetry"]
        values = [round(w["ratio"] * 100, 1) for w in metrics["windows"]]
        cpu = t['cpu_throttled_ratio']
        print(" ", phase, "bad% ", values, "HTTP", metrics["offered"], metrics["admitted"], metrics["ok"],
              "timeouts", metrics["errors"].get("timeout", 0), "cpu%", round(cpu * 100, 1) if cpu else cpu,
              "drops", t["police_drops"], "police seconds", round(t["police_seconds"], 1),
              "after action", metrics["good_pairs_after_first_action"])
