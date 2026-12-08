#!/usr/bin/env bash
set -euo pipefail

record="$(realpath -- "$1")"
: "${KUBECONFIG:?Cần kubeconfig của lab}"
export PATH="$PWD/third_party/bin:$PATH"
export PYTHONPATH="$PWD/src:$PWD/services/mec/src"
sha="$(git rev-parse HEAD)"
test "$sha" = "$(cat "$record/sha.txt")"
sha256sum -c "$record/calibrated-sha256.txt"
profile_names=(s1_compute s2_network s3_combined s4_dynamic)
repetition_count=5
seed=6
sla_target=0.05

for profile_name in "${profile_names[@]}"; do
    suite="$record/$profile_name"
    mkdir -- "$suite"
    printf '%s %s START\n' "$(TZ=Asia/Bangkok date -Is)" "$profile_name" | tee -a "$record/order.log"
    cp -- "scenarios/$profile_name.yaml" "$suite/profile.yaml"
    sha256sum -- "scenarios/$profile_name.yaml" config/defaults.yaml config/topology.yaml config/versions.yaml > "$suite/config.sha256"
    python3 -m mec_orchestrator.cli inspect > "$suite/before.json"
    diff -u "$record/lab-before.json" "$suite/before.json"
    kubectl --context kind-mec-k8s -n mec get deployment/mec -o=jsonpath='{.spec.template.spec.containers[?(@.name=="mec")].resources.limits}' > "$suite/deployment-limits.json"
    kubectl --context kind-mec-k8s -n mec get pods -l app=mec -o=jsonpath='{.items[0].spec.containers[?(@.name=="mec")].resources.limits}' > "$suite/pod-limits.json"
    diff -u "$record/deployment-limits.json" "$suite/deployment-limits.json"
    diff -u "$record/pod-limits.json" "$suite/pod-limits.json"
    git rev-parse HEAD > "$suite/sha.txt"
    benchmark_status=0
    python3 -u -m mec_orchestrator.experiments.cli run \
      --scenario "scenarios/$profile_name.yaml" --policy all \
      --allowed-violation-ratio "$sla_target" --repeats "$repetition_count" --seed "$seed" \
      --output "$suite/run" --execute 2>&1 | tee "$suite/run.log" || benchmark_status=$?
    printf '%s\n' "$benchmark_status" > "$suite/exit-status.txt"
    python3 -m mec_orchestrator.cli inspect > "$suite/after.json" 2> "$suite/after.stderr" || true
    tc -j -s filter show dev mec-n6-edge ingress > "$suite/tc-after.json" 2> "$suite/tc-after.stderr" || true
    python3 -m infrastructure.ovs.n6 inspect --edge kind > "$suite/n6-after.log" 2>&1 || true
    diff -u "$suite/before.json" "$suite/after.json"
    test "$benchmark_status" -eq 0
    python3 - "$suite" <<'PY'
import csv
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
run = root / "run"
baseline = json.loads((root / "before.json").read_text())["state"]
with (run / "summary.csv").open() as source:
    rows = list(csv.DictReader(source))
assert len(rows) == 20, len(rows)
for row in rows:
    trial_dir = run / f"{int(row['repetition']):03d}-{row['policy']}"
    trial = json.loads((trial_dir / "trial.json").read_text())
    assert trial["status"] == "complete" and trial["restored"] is True, trial_dir
    assert trial["before"] == trial["after_restore"] == baseline, trial_dir
tc = json.loads((root / "tc-after.json").read_text())
assert not any(a.get("kind") == "police" for f in tc for a in f.get("options", {}).get("actions", [])), tc
PY
    python3 -m mec_orchestrator.experiments.cli smoke --output "$suite/smoke-after" | tee "$suite/smoke-after.log"
    printf '%s %s COMPLETE\n' "$(TZ=Asia/Bangkok date -Is)" "$profile_name" | tee -a "$record/order.log"
done
