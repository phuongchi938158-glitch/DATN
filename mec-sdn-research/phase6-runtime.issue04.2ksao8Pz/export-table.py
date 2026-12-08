"""Export phase-level summary for Issue 04 handoff."""
import csv
import json
from pathlib import Path
import sys
import yaml

root = Path(sys.argv[1])
results = json.loads((root / "analysis.json").read_text())
ordered = [line.strip() for line in (root / "order.log").read_text().splitlines()
           if line.strip() in results]
rows = []
for run in ordered:
    result = results[run]
    profile = yaml.safe_load((root / run / "effective.yaml").read_text())
    suite = json.loads((root / run / "run" / "suite.json").read_text())
    source = (root / run / "source.txt").read_text().strip()
    for phase in profile["phases"]:
        data = result["phases"][phase["name"]]
        windows = data["windows"]
        duration = sum(w["end"] - w["start"] for w in windows)
        elapsed = data["telemetry"]["police_seconds"]
        drops = data["telemetry"]["police_drops"]
        rows.append({
            "trial": run, "profile": profile["scenario"], "phase": phase["name"],
            "seed": suite["seed"], "source_sha": source,
            "RPS": phase["offered_rps"], "PBKDF2": phase["pbkdf2_iterations"],
            "payload_bytes": phase["response_payload_bytes"], "initial_replicas": profile["initial_replicas"],
            "initial_rate_kbps": profile["initial_rate_kbps"], "initial_burst_kbit": profile["initial_burst_kbit"],
            "SLO_ms": profile["latency_limit_ms"], "SLA_violation_ratio": 0.05,
            "offered": data["offered"], "admitted": data["admitted"], "success": data["ok"],
            "timeout": data["errors"].get("timeout", 0), "errors": json.dumps(data["errors"]),
            "goodput_rps": round(data["ok"]/duration, 3),
            "response_mbps": sum(w["response_mbps"] * (w["end"] - w["start"]) for w in windows) / duration,
            "violation_ratios": json.dumps([round(w["ratio"], 4) for w in windows]),
            "worst_window_p95_ms": max((w["p95_ms"] for w in windows if w["p95_ms"] is not None), default=None),
            "cpu_throttle_ratio": data["telemetry"]["cpu_throttled_ratio"],
            "cpu_coverage_s": data["telemetry"]["cpu_seconds"],
            "police_drops": drops, "police_coverage_s": elapsed,
            "police_drops_per_s": drops / elapsed if drops is not None and elapsed else None,
            "good_pairs": json.dumps(data["good_pairs"]), "bad_pairs": json.dumps(data["bad_pairs"]),
            "good_pairs_after_first_action": json.dumps(data["good_pairs_after_first_action"]),
            "recovery_after_first_action_s": result["recovery_seconds"],
            "telemetry_errors": result["telemetry_errors"],
            "restored": result["restored"],
            "evidence": f"{run}/run/001-{'compute' if 'compute' in run else 'fixed'}",
        })
if not rows:
    raise SystemExit("No complete trial to export")
with (root / "results.csv").open("w", newline="") as stream:
    writer = csv.DictWriter(stream, rows[0])
    writer.writeheader()
    writer.writerows(rows)
