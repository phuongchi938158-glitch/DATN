#!/usr/bin/env bash
set -Eeuo pipefail
: "${KUBECONFIG:?Đặt KUBECONFIG tới một tệp kubeconfig riêng của lab}"
test -f "$KUBECONFIG" && test -r "$KUBECONFIG" || exit 1
export KUBECONFIG="$(realpath -- "$KUBECONFIG")"
evidence="$(cd "$(dirname "$0")" && pwd)"
cd "$(dirname "$evidence")"
export PATH="$PWD/third_party/bin:$PATH"
kube() { kubectl --context kind-mec-k8s --request-timeout=20s "$@"; }
trap 'rc=$?; trap - ERR; kube -n mec get pods,svc,endpointslices -o wide >"$evidence/phase4-kube-failure.log" 2>&1 || true; kube -n mec logs deployment/mec --tail=100 >"$evidence/phase4-pod-failure.log" 2>&1 || true; printf "Phase 4 stopped at exit %s\n" "$rc" >&2; exit "$rc"' ERR
test -s "$KUBECONFIG"
kube wait --for=condition=Ready node --all --timeout=120s
kube version -o yaml | tee "$evidence/phase4-versions.yaml"
cp "$evidence/phase4-first-load.log" "$evidence/phase4-load.log"
kube kustomize infrastructure/kubernetes/overlays/local >"$evidence/phase4-rendered.yaml"
kube apply -k infrastructure/kubernetes/overlays/local
kube -n mec rollout status deployment/mec --timeout=180s
kube -n mec get deployment,pods,svc,endpointslices -o wide | tee "$evidence/phase4-kube.log"
kube -n mec get svc/mec -o json >"$evidence/phase4-service.json"
kube -n mec get endpointslice -l kubernetes.io/service-name=mec -o json >"$evidence/phase4-endpoints.json"
python3 - "$evidence/phase4-endpoints.json" "$evidence/phase4-service.json" <<'PY'
import json
import sys
with open(sys.argv[1]) as source:
    items = json.load(source)["items"]
with open(sys.argv[2]) as source:
    service = json.load(source)
assert service["spec"]["type"] == "NodePort"
assert service["spec"]["externalTrafficPolicy"] == "Local"
assert any(port.get("nodePort") == 30080 for port in service["spec"]["ports"])
endpoints = [
    ep for item in items if item["kind"] == "EndpointSlice"
    and item["metadata"]["labels"]["kubernetes.io/service-name"] == "mec"
    for ep in item["endpoints"] if ep["conditions"]["ready"]
]
assert len(endpoints) == 1 and endpoints[0]["targetRef"]["kind"] == "Pod"
print("Confirmed NodePort 30080 and one Ready MEC Pod endpoint.")
PY

python3 -u infrastructure/ovs/n6.py cleanup 2>&1 | tee "$evidence/phase4-n6-cutover.log"
python3 -u infrastructure/ovs/n6.py apply --edge kind 2>&1 | tee -a "$evidence/phase4-n6-cutover.log"
python3 -u infrastructure/ovs/n6.py verify --edge kind 2>&1 | tee "$evidence/phase4-ue-mec.log"
kube -n mec logs deployment/mec --tail=200 >"$evidence/phase4-pod.log"
ue_source="$(python3 -c 'import json,sys; print(json.loads(open(sys.argv[1]).readline())[0]["prefsrc"])' "$evidence/phase4-ue-mec.log")"
grep -F "$ue_source - -" "$evidence/phase4-pod.log" | grep -F '/work?iterations=75000&payload_bytes=32' | tee "$evidence/phase4-source-ip.log"
