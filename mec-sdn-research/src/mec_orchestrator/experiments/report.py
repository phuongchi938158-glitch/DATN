"""Summaries with offered-request denominators and explicit evidence gaps."""

from collections import Counter
import csv
import json
from math import ceil, isfinite
from pathlib import Path


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def write_csv(path, rows, fields):
    with Path(path).open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[ceil(len(ordered) * fraction) - 1] if ordered else None


def summarize(requests, seconds, limit_ms):
    successes = [r for r in requests if r.get("status") == 200 and not r.get("error")]
    delays = [r["latency_ms"] for r in successes]
    admitted = sum(r["admitted"] for r in requests)
    errors = Counter(r["error"] for r in requests if r.get("error"))
    violations = len(requests) - len(successes) + sum(delay > limit_ms for delay in delays)
    return {
        "offered": len(requests), "admitted": admitted, "succeeded": len(successes),
        "violations": violations, "violation_ratio": violations / len(requests) if requests else None,
        "goodput_rps": len(successes) / seconds if seconds else None,
        "response_mbps": sum(r["bytes"] for r in successes) * 8 / seconds / 1_000_000 if seconds else None,
        "p50_ms": percentile(delays, 0.50), "p95_ms": percentile(delays, 0.95),
        "p99_ms": percentile(delays, 0.99), "errors": dict(errors),
    }


def recovery_seconds(windows, actions, target, count):
    action = next((a for a in actions if a["changed"] and a.get("converged") is not None), None)
    if action is None:
        return None
    streak = 0
    for window in windows:
        if window["start"] < action["converged"]:
            continue
        if window["phase"] != action["phase"]:
            return None
        streak = streak + 1 if window["violation_ratio"] <= target else 0
        if streak == count:
            return window["end"] - action["converged"]
    return None


def sla_recovery(windows, target, count=2):
    """Measure episodes in the ordered UE window rows written to windows.csv."""
    episodes = []
    phase_counts = {}
    episode = None
    previous = None
    streak = 0
    for window in windows:
        phase = window["phase"]
        phase_counts.setdefault(phase, 0)
        if episode is not None and phase != episode["phase"]:
            episode = None
        ratio = window["violation_ratio"]
        start, end = window["start"], window["end"]
        if not (ratio is not None and 0 <= ratio <= 1 and isfinite(start)
                and isfinite(end) and start < end):
            previous = None
            streak = 0
            continue
        if (previous is None or previous["phase"] != phase
                or previous["index"] + 1 != window["index"] or previous["end"] != start):
            streak = 0
        previous = window
        if ratio > target:
            streak = 0
            if episode is None:
                episode = {
                    "phase": phase, "start_window": window["index"], "start": start,
                    "status": "unrecovered", "recovery_window": None,
                    "recovered_at": None, "duration_seconds": None,
                }
                episodes.append(episode)
                phase_counts[phase] += 1
        elif episode is not None:
            streak += 1
            if streak == count:
                episode.update(
                    status="recovered", recovery_window=window["index"],
                    recovered_at=end, duration_seconds=end - episode["start"],
                )
                episode = None
                streak = 0
    durations = [e["duration_seconds"] for e in episodes if e["status"] == "recovered"]
    return {
        "sla_episodes": episodes,
        "sla_violation_episodes_by_phase": phase_counts,
        "sla_violation_episodes": len(episodes),
        "sla_unrecovered_episodes": len(episodes) - len(durations),
        "sla_longest_recovery_seconds": max(durations, default=None),
    }


def sampled_limit_seconds(intervals, resource, suffix):
    total = 0
    if not intervals:
        return None
    for interval in intervals:
        duration = interval["end"] - interval["start"]
        for limits in interval["ready_limits"]:
            raw = limits.get(resource, "")
            if not isinstance(raw, str) or not raw.endswith(suffix) or not raw[:-len(suffix)].isdigit():
                return None
            total += duration * int(raw[:-len(suffix)])
    return total


def evidence(scenario, windows, actions, intervals):
    if not windows:
        return {}
    first = windows[0]["start"]
    last = windows[-1]["end"]
    baseline_end = next((a["started"] for a in actions if a["changed"]), last)
    baseline = [i for i in intervals if first <= i["start"] < i["end"] <= baseline_end]
    cgroups = [cpu for i in baseline for cpu in i["cpu"].values()]
    periods = sum(c["nr_periods"] for c in cgroups)
    throttled = sum(c["nr_throttled"] for c in cgroups)
    ratio = throttled / periods if periods else None
    policers = [i["policer"]["police_drops"] for i in baseline if i["policer"] is not None]
    drops = sum(policers) if policers else None
    compute = ratio is not None and ratio >= 0.05
    healthy_cpu = ratio is not None and ratio < 0.05
    network = drops is not None and drops > 0
    expected = scenario.expected_bottleneck
    supported = None
    if ratio is not None:
        if expected == "compute":
            supported = compute and scenario.initial_policing.rate_kbps == 0
        elif drops is not None and expected in ("combined", "network"):
            supported = network and (compute if expected == "combined" else healthy_cpu)
    aligned = [i for i in intervals if first <= i["start"] < i["end"] <= last]
    covered = sum(i["end"] - i["start"] for i in aligned)
    traffic = [i for i in baseline if i["traffic"] is not None]
    traffic_seconds = sum(i["end"] - i["start"] for i in traffic)
    return {
        "initial_profile_supported": supported,
        "expected_bottleneck": expected,
        "baseline_throttled_period_ratio": ratio,
        "baseline_policer_drops": drops,
        "baseline_return_port_rx_mbps": (
            sum(i["traffic"]["rx_bytes"] for i in traffic) * 8 / traffic_seconds / 1_000_000
            if traffic_seconds else None
        ),
        "baseline_sample_intervals": len(baseline),
        "ready_replica_seconds_sampled": sum(
            (i["end"] - i["start"]) * i["ready_replicas"] for i in aligned
        ),
        "resource_coverage_seconds": covered,
        "ready_cpu_limit_millicore_seconds_sampled": sampled_limit_seconds(aligned, "cpu", "m"),
        "ready_memory_limit_mib_seconds_sampled": sampled_limit_seconds(aligned, "memory", "Mi"),
    }
