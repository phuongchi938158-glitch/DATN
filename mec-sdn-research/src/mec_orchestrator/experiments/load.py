"""Launch a bounded open-loop worker in the active UE namespace."""

from contextlib import contextmanager
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
from time import monotonic, sleep
from uuid import uuid4

from infrastructure.ovs import n6

WORKER = Path(__file__).with_name("worker.py")
IMAGE = "mec-benchmark:local"


@contextmanager
def start(ue, env, scenario, output):
    name = f"mec-exp-{uuid4().hex[:12]}"
    config = {
        "host": env["EDGE_ADDRESS"], "port": int(env["PROBE_PORT"]),
        "windows": [asdict(w) for w in scenario.windows], "timeout": scenario.window_timeout,
        "max_inflight": scenario.max_inflight, "late_ms": scenario.late_ms,
    }
    stdout = output / "load.jsonl"
    with stdout.open("w") as stream, (output / "load.stderr.log").open("w") as errors:
        process = subprocess.Popen([
            "docker", "run", "--rm", "--name", name, "--pull", "never", "--read-only",
            "--cap-drop", "ALL", "--network", f"container:{ue}", "--entrypoint", "python",
            IMAGE, "-c", WORKER.read_text(), json.dumps(config),
        ], stdout=stream, stderr=errors)
        try:
            yield events(process, stdout, 45 + sum(w.seconds for w in scenario.windows))
        finally:
            if process.poll() is None:
                try:
                    removal = n6.docker("rm", "-f", name, capture=True, check=False)
                    if removal.returncode and "No such container" not in removal.stderr:
                        raise RuntimeError(f"Could not remove UE worker {name}: {removal.stderr.strip()}")
                finally:
                    if process.poll() is None:
                        process.terminate()
                        try:
                            process.wait(timeout=4)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()


def events(process, path, timeout):
    deadline = monotonic() + timeout
    with path.open() as source:
        while True:
            start_at = source.tell()
            line = source.readline()
            if line.endswith("\n"):
                yield json.loads(line)
                continue
            source.seek(start_at)
            result = process.poll()
            if result is not None:
                if result != 0 or line:
                    raise RuntimeError(f"UE worker exited {result}, see load.stderr.log")
                return
            if monotonic() >= deadline:
                raise TimeoutError("UE worker exceeded its schedule and cleanup allowance")
            sleep(0.05)
