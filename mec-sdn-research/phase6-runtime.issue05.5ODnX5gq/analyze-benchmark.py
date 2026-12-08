"""Generate Issue 05 tables from existing benchmark artifacts, without accessing the lab."""

import argparse
from collections import Counter, defaultdict
import csv
import json
from math import isclose
from pathlib import Path
from statistics import median, quantiles

from mec_orchestrator.experiments.report import percentile, sla_recovery, summarize


PROFILES = ("s1_compute", "s2_network", "s3_combined", "s4_dynamic")
POLICIES = ("fixed", "compute", "network", "joint")
ERRORS = ("timeout", "http_status", "connection", "invalid_response", "scheduler_late", "inflight_limit")


def read_json(path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def read_csv(path):
    if not path.exists():
        return []
    with path.open(newline="") as source:
        return list(csv.DictReader(source))


def write_csv(path, rows):
    if not rows:
        return
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def requests_and_windows(events, csv_rows, scenario, metadata):
    marker = events[0] if events else {}
    events = events[1:]
    schedule = scenario["windows"]
    if marker.get("event") != "start" or marker["end"] - marker["started"] != sum(w["seconds"] for w in schedule):
        raise ValueError("Missing or incorrect UE schedule marker")
    if len(csv_rows) != len(events) or len(events) != len(schedule):
        raise ValueError("Missing or extra UE window records")
    previous_end = marker["started"]
    windows = []
    for index, (event, row, spec) in enumerate(zip(events, csv_rows, schedule)):
        ids_match = event["index"] == int(row["index"]) == index and event["phase"] == row["phase"] == spec["phase"]
        times_match = (event["start"] == float(row["start"]) == previous_end
                       and event["end"] == float(row["end"]) == previous_end + spec["seconds"])
        if event["event"] != "window" or not ids_match or not times_match:
            raise ValueError(f"Window {index}: index, phase or timestamps differ")
        requests = event["requests"]
        if len(requests) != spec["seconds"] * spec["offered_rps"]:
            raise ValueError(f"Window {index}: offered schedule length differs")
        for slot, request in enumerate(requests):
            expected_due = event["start"] + slot / spec["offered_rps"]
            if not isclose(request["due"], expected_due, rel_tol=0, abs_tol=1e-6):
                raise ValueError(f"Window {index}: incorrect due time at slot {slot}")
        metrics = summarize(requests, spec["seconds"], scenario["latency_ms"])
        for name in ("offered", "admitted", "succeeded", "violations", "violation_ratio", "goodput_rps"):
            if metrics[name] != float(row[name]):
                raise ValueError(f"Window {index}: {name} differs from UE records")
        windows.append({**event, **metrics})
        previous_end = event["end"]
    if sum(w["offered"] for w in windows) != metadata["offered"]:
        raise ValueError("Trial offered total differs from UE records")
    return windows


def aggregate_windows(windows, latency_ms):
    requests = [r for window in windows for r in window["requests"]]
    duration = sum(w["end"] - w["start"] for w in windows)
    metrics = summarize(requests, duration, latency_ms)
    errors = metrics["errors"]
    columns = ("offered", "admitted", "succeeded", "violations", "violation_ratio", "goodput_rps")
    return {
        "load_seconds": duration,
        **{column: metrics[column] for column in columns},
        "p95_http_ms": metrics["p95_ms"],
        "worst_window_p95_ms": max((w["p95_ms"] for w in windows if w["p95_ms"] is not None), default=None),
        "errors_total": sum(errors.values()),
        **{f"errors_{error}": errors.get(error, 0) for error in ERRORS},
    }


def telemetry_metrics(samples, intervals, first, last):
    errors_by_source = Counter(
        "pod_discovery" if e.startswith("Pod discovery:") else "ovs" if e.startswith("OVS port:")
        else "pod_cpu" if e.startswith("Pod ") else "other"
        for sample in samples for e in sample["errors"]
    )
    output = {
        "telemetry_samples": len(samples) if samples else None,
        "telemetry_errors": sum(errors_by_source.values()) if samples else None,
        **{f"telemetry_errors_{source}": errors_by_source[source] if samples else None
           for source in ("pod_discovery", "pod_cpu", "ovs", "other")},
        "resource_coverage_seconds_raw": None,
        "replica_coverage_seconds": None, "replica_coverage_pct": None, "ready_replica_seconds_sampled": None,
        "n6_counter_coverage_seconds": None,
    }
    if first is None or not samples:
        return output
    aligned = [i for i in intervals if first <= i["start"] < i["end"] <= last]
    sample_by_end = {s["end"]: s for s in samples}
    complete_pods = [
        i for i in aligned
        if (sample := sample_by_end[i["start"]])["pods"]
        and not any(error.startswith("Pod ") for error in sample["errors"])
    ]
    coverage = sum(i["end"] - i["start"] for i in complete_pods)
    output.update(
        resource_coverage_seconds_raw=sum(i["end"] - i["start"] for i in aligned),
        replica_coverage_seconds=coverage,
        replica_coverage_pct=100 * coverage / (last - first),
        ready_replica_seconds_sampled=(
            sum((i["end"] - i["start"]) * i["ready_replicas"] for i in complete_pods) if coverage else None
        ),
        n6_counter_coverage_seconds=sum(i["end"] - i["start"] for i in aligned if i["traffic"] is not None),
    )
    return output


def expected_initial(initial, scenario):
    deployment = initial.get("deployment", {})
    expected = scenario["initial_replicas"]
    return (
        initial.get("policing") == scenario["initial_policing"]
        and all(deployment.get(k) == expected for k in ("desired", "ready", "available", "updated", "ready_endpoints"))
        and deployment.get("terminating_pods") == 0 and deployment.get("generation_observed") is True
    )


def describe_action(key, position, action, next_action, windows, latency_ms):
    plan = action["plan"]
    observed = action.get("observed", {})
    decision = plan["action"]
    converged = action.get("converged")
    cutoff = next_action["started"] if next_action else float("inf")
    after = [w for w in windows if converged is not None and converged <= w["start"] < w["end"] <= cutoff
             and w["phase"] == action["phase"]]
    longest = 0
    streak = 0
    previous = None
    for w in after:
        streak = streak + 1 if previous is not None and w["index"] == previous + 1 else 1
        longest = max(longest, streak)
        previous = w["index"]
    post = aggregate_windows(after, latency_ms) if longest >= 2 else {}
    first = windows[0]["start"] if windows else None
    observed_replicas = observed.get("deployment", {}).get("desired")
    observed_rate = observed.get("policing", {}).get("rate_kbps")
    return {
        **key, "decision": position, "window": action["window"], "phase": action["phase"],
        "window_start": action.get("window_start"), "window_end": action.get("window_end"),
        "status": action["status"], "reason": decision["reason"], "error": action.get("error"),
        "observation_violation_ratio": plan["observation"]["violation_ratio"],
        "started": action["started"], "converged": converged,
        "started_from_load_s": action["started"] - first if first is not None else None,
        "converged_from_load_s": converged - first if first is not None and converged is not None else None,
        "replicas_before": plan["observation"]["replicas"], "replicas_target": decision["replicas"],
        "replicas_observed": observed_replicas,
        "rate_kbps_before": plan["observation"]["rate_kbps"], "rate_kbps_target": decision["rate_kbps"],
        "rate_kbps_observed": observed_rate,
        "burst_kbit_before": plan["before"]["policing"]["burst_kbit"],
        "burst_kbit_observed": observed.get("policing", {}).get("burst_kbit"),
        "replicas_changed": action["status"] == "converged" and observed_replicas != plan["observation"]["replicas"],
        "rate_changed": action["status"] == "converged" and observed_rate != plan["observation"]["rate_kbps"],
        "full_windows_post_convergence": len(after) if converged is not None else None,
        "longest_consecutive_post_convergence": longest if converged is not None else None,
        "post_convergence_violation_ratio": post.get("violation_ratio"),
        "post_convergence_goodput_rps": post.get("goodput_rps"),
    }


def rate_hold(initial, actions, valid, first, last):
    rate_requests = [a for a in actions if a["rate_kbps_target"] is not None]
    if not valid or first is None or initial is None:
        return None, "missing valid schedule or initial rate"
    if not rate_requests:
        return 0, "no rate change requested"
    action = rate_requests[0]
    if (len(rate_requests) != 1 or not action["rate_changed"]
            or action["rate_kbps_observed"] <= initial):
        return None, "insufficient readback to bound the widened interval"
    return max(0, last - max(first, action["converged"])), "lower bound from convergence to end of load; restore follows worker exit"


def collect_trial(directory, key, suite, baseline, summary_row):
    scenario = suite["scenario"]
    metadata = read_json(directory / "trial.json", {})
    actions = read_json(directory / "actions.json", [])
    samples = read_jsonl(directory / "telemetry.jsonl")
    intervals = read_json(directory / "intervals.json", [])
    settings = metadata.get("settings")
    initial = metadata.get("initial", {})
    before = metadata.get("before")
    after = metadata.get("after_restore")
    snapshot_match = before == after == baseline and baseline is not None
    exclusions = []
    if metadata.get("status") != "complete":
        exclusions.append("trial did not complete")
    if metadata.get("restored") is not True or not snapshot_match:
        exclusions.append("restore or baseline snapshot mismatch")
    if (not expected_initial(initial, scenario) or metadata.get("parameters") != scenario
            or metadata.get("sustained_windows") != suite["sustained_windows"]
            or settings != {"allowed_violation_ratio": suite["target"], "max_replicas": 3,
                            "high_rate_kbps": scenario["relax_rate_kbps"]}):
        exclusions.append("initial or effective configuration mismatch")
    if any(pod["limits"] != {"cpu": "500m", "memory": "128Mi"}
           for sample in samples for pod in sample["pods"].values() if pod["ready"]):
        exclusions.append("observed Ready Pod limits differ from handoff")
    if metadata and (not summary_row or summary_row["status"] != metadata["status"]):
        exclusions.append("suite summary row missing or status differs")
    try:
        windows = requests_and_windows(
            read_jsonl(directory / "load.jsonl"), read_csv(directory / "windows.csv"), scenario, metadata
        )
        recovery = sla_recovery(windows, suite["target"], suite["sustained_windows"])
        if any(metadata.get(k) != v for k, v in recovery.items()):
            raise ValueError("SLA recovery output differs from UE windows")
    except (KeyError, TypeError, ValueError) as error:
        windows = []
        exclusions.append(str(error))
    valid = not exclusions
    first, last = (windows[0]["start"], windows[-1]["end"]) if windows else (None, None)
    decisions = [
        describe_action(key, i + 1, a, actions[i + 1] if i + 1 < len(actions) else None, windows, scenario["latency_ms"])
        for i, a in enumerate(actions)
    ]
    initial_policing = initial.get("policing", {})
    final_policing = (after or {}).get("policing", {})
    hold_seconds, hold_basis = rate_hold(initial_policing.get("rate_kbps"), decisions, valid, first, last)
    trial = {
        **key, "valid": valid, "exclusion_reasons": "; ".join(exclusions),
        "status": metadata.get("status"), "restored": metadata.get("restored"),
        "snapshot_match": snapshot_match, "error": metadata.get("error"), "restore_error": metadata.get("restore_error"),
        **(aggregate_windows(windows, scenario["latency_ms"]) if windows else {}),
        **{k: metadata.get(k) for k in (
            "recovery_seconds", "sla_violation_episodes", "sla_unrecovered_episodes", "sla_longest_recovery_seconds",
            "seconds_above_target", "actions_attempted", "actions_changed", "initial_profile_supported",
            "baseline_throttled_period_ratio", "baseline_policer_drops", "load_worker_image_id",
        )},
        "decision_count": len(actions) if (directory / "actions.json").exists() else None,
        "replica_changed": any(a["replicas_changed"] for a in decisions),
        "rate_changed": any(a["rate_changed"] for a in decisions),
        "initial_rate_kbps": initial_policing.get("rate_kbps"), "initial_burst_kbit": initial_policing.get("burst_kbit"),
        "restored_rate_kbps": final_policing.get("rate_kbps"), "restored_burst_kbit": final_policing.get("burst_kbit"),
        "widened_rate_seconds_lower_bound": hold_seconds, "widened_rate_basis": hold_basis,
        **telemetry_metrics(samples, intervals, first, last),
    }
    episodes = [{**key, **episode} for episode in metadata.get("sla_episodes", [])]
    phases = []
    for phase in dict.fromkeys(w["phase"] for w in windows):
        phase_windows = [w for w in windows if w["phase"] == phase]
        phase_episodes = [e for e in episodes if e["phase"] == phase]
        durations = [e["duration_seconds"] for e in phase_episodes if e["status"] == "recovered"]
        phases.append({
            **key, "valid": valid, "phase": phase, **aggregate_windows(phase_windows, scenario["latency_ms"]),
            "sla_violation_episodes": len(phase_episodes), "sla_unrecovered_episodes": len(phase_episodes) - len(durations),
            "sla_longest_recovery_seconds": max(durations, default=None),
        })
    return trial, phases, episodes, decisions


def statistics(values):
    result = {"n": len(values), "median": median(values) if values else None,
              "min": min(values, default=None), "max": max(values, default=None),
              "q1": None, "q3": None, "iqr": None}
    if len(values) >= 2:
        q1, _, q3 = quantiles(values, n=4, method="inclusive")
        result.update(q1=q1, q3=q3, iqr=q3 - q1)
    return result


def dispersion(rows, groups, columns):
    by_group = defaultdict(list)
    for row in rows:
        by_group[tuple(row[k] for k in groups)].append(row)
    for group, matches in by_group.items():
        valid = [row for row in matches if row["valid"]]
        for column in columns:
            values = [row[column] for row in valid if row.get(column) is not None]
            yield {**dict(zip(groups, group)), "metric": column, "trials_recorded": len(matches),
                   "trials_valid": len(valid), **statistics(values)}


def matched_pairs(trials):
    blocks = defaultdict(dict)
    for trial in trials:
        blocks[trial["profile"], trial["repetition"]][trial["policy"]] = trial
    for (profile, repetition), block in blocks.items():
        missing = [p for p in POLICIES if p not in block or not block[p]["valid"]]
        for policy in POLICIES[:-1]:
            result = {"profile": profile, "repetition": repetition, "baseline": policy,
                      "missing_or_invalid": ",".join(missing),
                      "violation_improvement_pp": None, "goodput_delta_rps": None,
                      "replica_seconds_delta": None, "joint_added_replica_actuator": None, "joint_added_rate_actuator": None}
            if not missing:
                joint, baseline = block["joint"], block[policy]
                resource = "ready_replica_seconds_sampled"
                result.update(
                    violation_improvement_pp=100 * (baseline["violation_ratio"] - joint["violation_ratio"]),
                    goodput_delta_rps=joint["goodput_rps"] - baseline["goodput_rps"],
                    replica_seconds_delta=(
                        joint[resource] - baseline[resource] if joint[resource] is not None and baseline[resource] is not None else None
                    ),
                    joint_added_replica_actuator=joint["replica_changed"] and not baseline["replica_changed"],
                    joint_added_rate_actuator=joint["rate_changed"] and not baseline["rate_changed"],
                )
            yield result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    trials, phases, episodes, decisions = [], [], [], []
    for profile in PROFILES:
        root = args.record / profile
        run = root / "run"
        suite = read_json(run / "suite.json")
        if suite is None:
            continue
        baseline = read_json(root / "before.json", {}).get("state")
        summary = {(int(r["repetition"]), r["policy"]): r for r in read_csv(run / "summary.csv")}
        for order, (repetition, policy) in enumerate(suite["policy_order"], 1):
            name = f"{repetition:03d}-{policy}"
            directory = run / name
            if not (directory / "trial.json").exists():
                continue
            key = {"profile": profile, "repetition": repetition, "policy": policy, "order": order,
                   "directory": f"{profile}/run/{name}"}
            trial, trial_phases, trial_episodes, trial_decisions = collect_trial(
                directory, key, suite, baseline, summary.get((repetition, policy))
            )
            trials.append(trial)
            phases.extend(trial_phases)
            episodes.extend(trial_episodes)
            decisions.extend(trial_decisions)
    trial_metrics = ("violation_ratio", "goodput_rps", "p95_http_ms", "ready_replica_seconds_sampled",
                     "replica_coverage_pct", "widened_rate_seconds_lower_bound",
                     "sla_longest_recovery_seconds", "recovery_seconds")
    pairs = list(matched_pairs(trials))
    pair_groups = defaultdict(list)
    for pair in pairs:
        pair_groups[pair["profile"], pair["baseline"]].append(pair)
    pair_dispersion = [
        {"profile": profile, "baseline": baseline, "metric": metric, **statistics(
            [p[metric] for p in group if p[metric] is not None]
        )}
        for (profile, baseline), group in pair_groups.items()
        for metric in ("violation_improvement_pp", "goodput_delta_rps", "replica_seconds_delta")
    ]
    valid_trials = {(t["profile"], t["repetition"], t["policy"]) for t in trials if t["valid"]}
    recovery_groups = defaultdict(Counter)
    recovered = defaultdict(list)
    for trial in trials:
        recovery_groups[trial["profile"], trial["policy"]]["valid_trials"] += int(trial["valid"])
    for episode in episodes:
        key = episode["profile"], episode["repetition"], episode["policy"]
        if key in valid_trials:
            group = episode["profile"], episode["policy"]
            recovery_groups[group][episode["status"]] += 1
            if episode["status"] == "recovered":
                recovered[group].append(episode["duration_seconds"])
    recovery_summary = [
        {"profile": profile, "policy": policy, "valid_trials": counts["valid_trials"],
         "episodes": counts["recovered"] + counts["unrecovered"], "unrecovered": counts["unrecovered"],
         **statistics(recovered[profile, policy])}
        for (profile, policy), counts in recovery_groups.items()
    ]
    for name, rows in {
        "trials": trials, "phases": phases, "sla-episodes": episodes, "decisions": decisions,
        "trial-dispersion": list(dispersion(trials, ("profile", "policy"), trial_metrics)),
        "phase-dispersion": list(dispersion(phases, ("profile", "phase", "policy"), trial_metrics[:3])),
        "recovery-dispersion": recovery_summary, "joint-pairs": pairs, "joint-dispersion": pair_dispersion,
    }.items():
        write_csv(args.output / f"{name}.csv", rows)
    print(f"Recorded {len(trials)} trial(s), valid {sum(t['valid'] for t in trials)}")


if __name__ == "__main__":
    main()
