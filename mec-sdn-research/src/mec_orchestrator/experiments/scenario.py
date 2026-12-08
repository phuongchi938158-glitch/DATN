"""Typed, validated experiment settings."""

from dataclasses import dataclass
from pathlib import Path

import yaml

from ..adapters.ovs import Policing


@dataclass(frozen=True)
class Window:
    phase: str
    seconds: int
    offered_rps: int
    iterations: int
    payload_bytes: int


@dataclass(frozen=True)
class Scenario:
    name: str
    windows: list[Window]
    initial_replicas: int
    initial_policing: Policing
    latency_ms: int
    relax_rate_kbps: int
    cooldown_seconds: int
    expected_bottleneck: str
    window_timeout: float = 2
    drain_seconds: int = 2
    max_inflight: int = 64
    late_ms: int = 50


def integer(data, key, low, high):
    value = data[key]
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{key} must be an integer in [{low}, {high}]")
    return value


def load_scenario(path: Path) -> Scenario:
    data = yaml.safe_load(path.read_text())
    window_seconds = integer(data, "window_seconds", 1, 60)
    phases = data["phases"]
    if not isinstance(phases, list) or not phases:
        raise ValueError("A scenario needs at least one phase")
    windows = []
    phase_names = set()
    for phase in phases:
        name = phase["name"]
        if not isinstance(name, str) or not name or name in phase_names:
            raise ValueError("Scenario phase names must be nonempty and unique")
        phase_names.add(name)
        rps = integer(phase, "offered_rps", 1, 1000)
        iterations = integer(phase, "pbkdf2_iterations", 0, 300000)
        payload = integer(phase, "response_payload_bytes", 0, 1048576)
        for _ in range(integer(phase, "windows", 1, 120)):
            windows.append(Window(name, window_seconds, rps, iterations, payload))
    rate = integer(data, "initial_rate_kbps", 0, 2**31 - 1)
    burst = integer(data, "initial_burst_kbit", 0, 2**31 - 1)
    target = integer(data, "high_rate_kbps", 1, 2**31 - 1)
    if target <= rate:
        raise ValueError("high_rate_kbps must exceed initial_rate_kbps")
    expected = data["expected_bottleneck"]
    if expected not in ("compute", "network", "combined", "dynamic"):
        raise ValueError("Unsupported expected_bottleneck")
    name = data["scenario"]
    if not isinstance(name, str) or not name.isidentifier():
        raise ValueError("scenario must be a Python-style identifier")
    if expected == "compute" and (rate or burst):
        raise ValueError("Compute-only trials require policing disabled")
    if expected in ("network", "combined") and (not rate or not burst):
        raise ValueError("Network or combined trials require a positive rate and burst")
    return Scenario(
        name=name,
        windows=windows,
        initial_replicas=integer(data, "initial_replicas", 1, 3),
        initial_policing=Policing(rate, burst),
        latency_ms=integer(data, "latency_limit_ms", 1, 2000),
        relax_rate_kbps=target,
        cooldown_seconds=integer(data, "cooldown_seconds", 1, 60),
        expected_bottleneck=expected,
    )


def smoke_scenario() -> Scenario:
    return Scenario(
        "smoke", [Window("smoke", 2, 2, 0, 32)], 1, Policing(0, 0), 500, 10000, 1, "dynamic"
    )
