"""Verify snapshots, tc readbacks, trial artifacts and offered schedules."""

import csv
import json
from pathlib import Path
import sys
import yaml

root = Path(sys.argv[1])
sha = (root / "source.txt").read_text()
original = json.loads((root / "lab-before.json").read_text())
trials = 0
for path in sorted(root.glob("*/run/001-*/trial.json")):
    trial = json.loads(path.read_text())
    detail = path.parent
    run = path.parents[1]
    case = path.parents[2]
    for filename in ("windows.csv", "load.jsonl", "telemetry.jsonl", "intervals.json", "actions.json"):
        assert (detail / filename).stat().st_size, detail / filename
    for filename in ("suite.json", "summary.csv"):
        assert (run / filename).stat().st_size, run / filename
    assert trial["status"] == "complete" and trial["restored"] is True, case
    assert trial["before"] == original["snapshot"] == trial["after_restore"], case
    assert json.loads((case / "before.json").read_text()) == original, case
    assert json.loads((case / "after.json").read_text()) == original, case
    assert (case / "source.txt").read_text() == sha, case
    initial = trial["initial"]
    profile = yaml.safe_load((case / "effective.yaml").read_text())
    expected = [(p["name"], p["offered_rps"] * profile["window_seconds"])
                for p in profile["phases"] for _ in range(p["windows"])]
    actual = [(w["phase"], int(w["offered"]))
              for w in csv.DictReader((detail / "windows.csv").open())]
    assert actual == expected, case
    rate, burst = profile["initial_rate_kbps"], profile["initial_burst_kbit"]
    assert trial["settings"]["allowed_violation_ratio"] == 0.05, case
    assert profile["latency_limit_ms"] == 500 and profile["window_seconds"] == 5, case
    assert initial["policing"] == {"rate_kbps": rate, "burst_kbit": burst}, case
    expected_replicas = profile["initial_replicas"]
    assert initial["deployment"]["ready"] == initial["deployment"]["ready_endpoints"] == expected_replicas, case
    raw = (case / "tc.log").read_text()
    if rate:
        assert f"rate {rate//1000}Mbit burst {burst//8}Kb" in raw, case
    else:
        assert "police " not in raw, case
    trials += 1
print(f"{trials} trial evidence bundles validated.")
