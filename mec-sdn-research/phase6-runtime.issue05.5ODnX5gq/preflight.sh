#!/usr/bin/env bash
set -euo pipefail

record="$(realpath -- "$1")"
: "${KUBECONFIG:?Cần kubeconfig của lab}"
export PATH="$PWD/third_party/bin:$PATH"
export PYTHONPATH="$PWD/src:$PWD/services/mec/src"

git rev-parse HEAD > "$record/sha.txt"
git merge-base --is-ancestor e037f73 HEAD
git merge-base --is-ancestor 35b3350 HEAD
python3 --version > "$record/python.txt"
git show 35b3350:mec-sdn-research/phase6-runtime.issue04-scale.Dx9rhfug/calibrated-sha256.txt > "$record/calibrated-sha256.txt"
sha256sum -c "$record/calibrated-sha256.txt" | tee "$record/hash-check.log"
python3 -m unittest discover -s tests -v > "$record/offline-tests.log" 2>&1
python3 -m mec_orchestrator.experiments.cli validate-config scenarios/*.yaml | tee "$record/validate.log"
python3 -m mec_orchestrator.cli inspect > "$record/lab-before.json"
kubectl --context kind-mec-k8s -n mec get deployment/mec -o=jsonpath='{.spec.template.spec.containers[?(@.name=="mec")].resources.limits}' > "$record/deployment-limits.json"
kubectl --context kind-mec-k8s -n mec get pods -l app=mec -o=jsonpath='{.items[0].spec.containers[?(@.name=="mec")].resources.limits}' > "$record/pod-limits.json"
python3 -m infrastructure.ovs.n6 inspect --edge kind > "$record/n6-before.log" 2>&1
tc -j -s filter show dev mec-n6-edge ingress > "$record/tc-before.json"

python3 - "$record" <<'PY'
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
actual = json.loads((root / "lab-before.json").read_text())["state"]
expected = json.loads(Path("phase6-runtime.issue04-scale.Dx9rhfug/lab-final.json").read_text())["snapshot"]
assert actual == expected, (actual, expected)
for name in ("deployment-limits.json", "pod-limits.json"):
    assert json.loads((root / name).read_text()) == {"cpu": "500m", "memory": "128Mi"}, name
tc = json.loads((root / "tc-before.json").read_text())
assert not any(a.get("kind") == "police" for f in tc for a in f.get("options", {}).get("actions", [])), tc
PY

python3 -m mec_orchestrator.experiments.cli smoke --output "$record/smoke-before" | tee "$record/smoke-before.log"
