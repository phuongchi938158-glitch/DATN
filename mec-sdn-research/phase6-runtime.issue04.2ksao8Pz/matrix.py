"""Write pilot variants from the four original profiles."""
from copy import deepcopy
from pathlib import Path
import sys
import yaml

root = Path(sys.argv[1])
out = root / "profiles"
out.mkdir(exist_ok=True)
presets = {file.stem: yaml.safe_load(file.read_text()) for file in (root / "baseline-profiles").glob("s*.yaml")}
def emit(tag, name, replicas=1, rate=None, rps=None, iterations=None, high_windows=None, low_rps=None):
    data = deepcopy(presets[name])
    data["initial_replicas"] = replicas
    if rate is not None:
        data["initial_rate_kbps"] = rate
        if data["high_rate_kbps"] <= rate:
            data["high_rate_kbps"] = rate + 1  # Required by loader for the fixed control.
    for phase in data["phases"]:
        if rps is not None and phase["name"] in ("steady", "high"):
            phase["offered_rps"] = rps
        if low_rps is not None and phase["name"] in ("low", "return_to_low"):
            phase["offered_rps"] = low_rps
        if iterations is not None:
            phase["pbkdf2_iterations"] = iterations
        if high_windows is not None and phase["name"] == "high":
            phase["windows"] = high_windows
    (out / f"{tag}.yaml").write_text(yaml.safe_dump(data, sort_keys=False))

for replicas in (1, 2):
    emit(f"s1-r{replicas}", "s1_compute", replicas)
for rate in (4000, 20000):
    emit(f"s2-{rate}", "s2_network", rate=rate)
    for replicas in (1, 2):
        emit(f"s3-r{replicas}-{rate}", "s3_combined", replicas, rate=rate)
emit("s4", "s4_dynamic")

for replicas in (1, 2):
    for rps in (3, 4, 5):
        emit(f"s1-r{replicas}-{rps}rps", "s1_compute", replicas, rps=rps)
emit("s4-3rps", "s4_dynamic", rps=3, high_windows=12, low_rps=1)
emit("s4-4rps", "s4_dynamic", rps=4, high_windows=12, low_rps=1)
emit("s4-5rps", "s4_dynamic", rps=5, high_windows=12, low_rps=1)

for iterations in (12000, 9000, 15000):
    for replicas in (1, 2):
        emit(f"s1-r{replicas}-24rps-{iterations}", "s1_compute", replicas, iterations=iterations)
    emit(f"s4-24rps-{iterations}", "s4_dynamic", high_windows=14, iterations=iterations)

for rps in (12, 14, 16):
    for replicas in (1, 2):
        emit(f"s1-r{replicas}-{rps}rps-12000", "s1_compute", replicas, rps=rps, iterations=12000)
    emit(f"s4-{rps}rps-12000", "s4_dynamic", rps=rps, high_windows=14, low_rps=4, iterations=12000)
