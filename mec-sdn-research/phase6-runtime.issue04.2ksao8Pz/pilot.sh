#!/usr/bin/env bash
set -euo pipefail
: "${KUBECONFIG:?Supply a private kubeconfig for the lab}"
: "${EVIDENCE:?Supply the pilot evidence directory}"
export PATH="$PWD/third_party/bin:$PATH"
export PYTHONPATH="$PWD:$PWD/src"
runner=(python3 -m mec_orchestrator.experiments.cli)
check() {
  python3 - <<'PY'
from dataclasses import asdict
from pathlib import Path
import json
import sys

from infrastructure.ovs import n6
from mec_orchestrator.adapters.k8s import KubectlAdapter
from mec_orchestrator.adapters.ovs import OvsDbAdapter
from mec_orchestrator.controller import Controller
from mec_orchestrator.experiments.runner import preflight

env = n6.configuration()
k8s = KubectlAdapter(env["KUBE_CONTEXT"])
ovs = OvsDbAdapter(lambda op, values: n6.helper({**env, **values}, op, capture=True).stdout)
snapshot, ue = preflight(Controller(k8s, ovs), env)
port = env["EDGE_PORT"]
filters = json.loads(n6.command("tc", "-j", "-s", "filter", "show", "dev", port, "ingress", capture=True).stdout)
actions = [action for rule in filters for action in rule.get("options", {}).get("actions", [])
           if action.get("kind") == "police"]
if bool(actions) != bool(snapshot.policing.rate_kbps):
    raise SystemExit("OVSDB and tc disagree on whether ingress police is present")
print(json.dumps({"snapshot": asdict(snapshot), "tc_port": port, "police_actions": actions,
                  "ue_ready_http": 200}, indent=2))
PY
}
case "$1" in
  snapshot)
    check
    ;;
  preflight)
    check > "$EVIDENCE/lab-before.json"
    kubectl --context kind-mec-k8s -n mec get deployment mec -o json > "$EVIDENCE/deployment-before.json"
    kubectl --context kind-mec-k8s -n mec get endpointslices -l kubernetes.io/service-name=mec -o json > "$EVIDENCE/endpoints-before.json"
    docker exec mec-ran-ue-1 ip -j route get 10.47.0.2 > "$EVIDENCE/ue-route.json"
    "${runner[@]}" validate-config scenarios/*.yaml | tee "$EVIDENCE/validate-original.log"
    "${runner[@]}" smoke --output "$EVIDENCE/smoke" | tee "$EVIDENCE/smoke.log"
    check > "$EVIDENCE/smoke-post.json"
    cmp "$EVIDENCE/lab-before.json" "$EVIDENCE/smoke-post.json"
    ;;
  trial)
    scenario="$2"
    policy="$3"
    trial="$4"
    seed="$5"
    mkdir "$EVIDENCE/$trial"
    out="$EVIDENCE/$trial"
    git rev-parse HEAD > "$out/source.txt"
    cp "$scenario" "$out/effective.yaml"
    check > "$out/before.json"
    cmp "$EVIDENCE/lab-before.json" "$out/before.json"
    "${runner[@]}" validate-config "$out/effective.yaml" > "$out/validate.log"
    (
      while true; do
        date -Iseconds
        tc -s filter show dev mec-n6-edge ingress
        sleep 2
      done
    ) > "$out/tc.log" &
    monitor=$!
    stop_monitor() {
      kill "$monitor" 2>/dev/null || true
      wait "$monitor" 2>/dev/null || true
    }
    trap stop_monitor EXIT
    command=("${runner[@]}" run --scenario "$out/effective.yaml" --policy "$policy" --allowed-violation-ratio 0.05 --repeats 1 --seed "$seed" --output "$out/run" --execute)
    printf '%q ' "${command[@]}" > "$out/command.sh"
    printf '\n' >> "$out/command.sh"
    date -Iseconds >> "$EVIDENCE/order.log"
    printf '%s\n' "$trial" >> "$EVIDENCE/order.log"
    result=0
    "${command[@]}" 2>&1 | tee "$out/runner.log" || result=$?
    stop_monitor
    trap - EXIT
    check > "$out/after.json"
    cmp "$out/before.json" "$out/after.json"
    test "$result" = 0
    python3 - "$out/run/001-$policy/trial.json" <<'PY'
import json,sys
with open(sys.argv[1]) as stream:
    trial = json.load(stream)
assert trial["status"] == "complete" and trial["restored"] is True, trial.get("restore_error")
assert trial["before"] == trial["after_restore"], "Runner snapshots differ"
PY
    ;;
esac
