"""Sample MEC cgroup CPU counters and N6 return-port counters."""

import json
from pathlib import Path
from threading import Event, Thread
from time import monotonic

from infrastructure.ovs import n6


def cpu_stat(output):
    return {key: int(value) for key, value in (line.split() for line in output.splitlines())}


def network(port: str) -> dict:
    root = Path("/sys/class/net") / port
    counters = {
        key: int((root / "statistics" / key).read_text())
        for key in ("rx_packets", "rx_bytes", "tx_packets", "tx_bytes", "rx_dropped", "tx_dropped")
    }
    filters = json.loads(n6.command("tc", "-j", "-s", "filter", "show", "dev", port, "ingress", capture=True).stdout)
    policers = [
        action for rule in filters for action in rule.get("options", {}).get("actions", [])
        if action.get("kind") == "police"
    ]
    drops = [action.get("stats", {}).get("drops") for action in policers]
    counters["police_drops"] = sum(drops) if drops and all(type(d) is int for d in drops) else None
    return {"interface_index": int((root / "ifindex").read_text()), **counters}


class Collector:
    def __init__(self, k8s, port, destination, interval=2):
        self.k8s = k8s
        self.port = port
        self.destination = destination
        self.interval = interval
        self.halt = Event()
        self.thread = Thread(target=self._run, name="mec-telemetry")

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.halt.set()
        self.thread.join()

    def sample(self):
        before = monotonic()
        sample = {"start": before, "pods": {}, "errors": []}
        try:
            matching = json.loads(self.k8s.run("get", "pods", "-l", "app=mec", "-o", "json"))
            for pod in matching["items"]:
                metadata = pod["metadata"]
                limits = next(
                    (c.get("resources", {}).get("limits", {})
                     for c in pod["spec"]["containers"] if c["name"] == "mec"),
                    {},
                )
                for status in pod.get("status", {}).get("containerStatuses", []):
                    if status["name"] != "mec" or "running" not in status["state"]:
                        continue
                    try:
                        output = self.k8s.run("exec", metadata["name"], "-c", "mec",
                                              "--", "cat", "/sys/fs/cgroup/cpu.stat")
                        identity = f'{metadata["uid"]}/{status["containerID"]}'
                        sample["pods"][identity] = {
                            "name": metadata["name"], "ready": status["ready"],
                            "restart_count": status["restartCount"], "cpu": cpu_stat(output),
                            "limits": limits,
                        }
                    except Exception as error:
                        sample["errors"].append(f'Pod {metadata["name"]}: {error}')
        except Exception as error:
            sample["errors"].append(f"Pod discovery: {error}")
        try:
            sample["network"] = network(self.port)
        except Exception as error:
            sample["errors"].append(f"OVS port: {error}")
        sample["end"] = monotonic()
        return sample

    def _run(self):
        with self.destination.open("w", buffering=1) as output:
            while True:
                started = monotonic()
                sample = self.sample()
                output.write(json.dumps(sample) + "\n")
                if self.halt.wait(max(0, self.interval - (monotonic() - started))):
                    break
            output.write(json.dumps(self.sample()) + "\n")


def counter_delta(before, after, fields):
    if any(type(before.get(key)) is not int or type(after.get(key)) is not int or after[key] < before[key]
           for key in fields):
        return None
    return {key: after[key] - before[key] for key in fields}


def interval_deltas(samples):
    fields = ("usage_usec", "nr_periods", "nr_throttled", "throttled_usec")
    for before, after in zip(samples, samples[1:]):
        start, end = before["end"], after["end"]
        if end <= start:
            continue
        cpu = {}
        for identity in before["pods"].keys() & after["pods"].keys():
            delta = counter_delta(before["pods"][identity]["cpu"], after["pods"][identity]["cpu"], fields)
            if delta is not None:
                cpu[identity] = delta
        left, right = before.get("network", {}), after.get("network", {})
        traffic = policing = None
        if left.get("interface_index") == right.get("interface_index"):
            traffic = counter_delta(left, right, ("rx_bytes", "tx_bytes", "rx_packets", "tx_packets"))
            policing = counter_delta(left, right, ("police_drops",))
        yield {
            "start": start, "end": end, "cpu": cpu, "traffic": traffic, "policer": policing,
            "ready_replicas": sum(p["ready"] for p in before["pods"].values()),
            "ready_limits": [p["limits"] for p in before["pods"].values() if p["ready"]],
        }
