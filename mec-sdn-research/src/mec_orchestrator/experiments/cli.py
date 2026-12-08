"""Run MEC experiment smoke tests or explicitly enabled benchmark trials."""

import argparse
from dataclasses import asdict
import fcntl
from math import isfinite
from pathlib import Path
import random
import subprocess
import sys
from tempfile import mkdtemp

import yaml

from infrastructure.ovs import n6

from ..adapters.k8s import KubectlAdapter
from ..adapters.ovs import OvsDbAdapter
from ..controller import Controller, POLICIES
from .report import write_csv, write_json
from .runner import trial
from .scenario import load_scenario, smoke_scenario

SUMMARY_FIELDS = (
    "scenario", "repetition", "policy", "status", "offered", "succeeded", "violations", "violation_ratio",
    "goodput_rps", "worst_window_p95_ms", "seconds_above_target",
    "actions_attempted", "actions_changed", "recovery_seconds", "initial_profile_supported",
    "baseline_throttled_period_ratio", "baseline_policer_drops", "telemetry_errors", "restored",
    "ready_replica_seconds_sampled", "resource_coverage_seconds",
    "ready_cpu_limit_millicore_seconds_sampled", "ready_memory_limit_mib_seconds_sampled",
    "sla_violation_episodes", "sla_unrecovered_episodes", "sla_longest_recovery_seconds",
)


def parser():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--kubeconfig")
    commands = args.add_subparsers(dest="command", required=True)
    check = commands.add_parser("validate-config")
    check.add_argument("scenario", nargs="+", type=Path)
    for name in ("smoke", "run"):
        command = commands.add_parser(name)
        command.add_argument("--output", type=Path, help="New output directory")
        if name == "run":
            command.add_argument("--scenario", type=Path, required=True)
            command.add_argument("--policy", choices=[*POLICIES, "all"], required=True)
            command.add_argument("--allowed-violation-ratio", type=float, required=True)
            command.add_argument("--repeats", type=int, default=1)
            command.add_argument("--seed", type=int, default=6)
            command.add_argument("--execute", action="store_true",
                                 help="Allow scheduled UE benchmark load and lab replica/policer changes")
    return args


def run_suite(args):
    live = args.command == "run"
    if live and not args.execute:
        raise ValueError("A benchmark requires explicit --execute; use smoke for the low-rate check")
    scenario = load_scenario(args.scenario) if live else smoke_scenario()
    target = args.allowed_violation_ratio if live else 0.05
    repeats = args.repeats if live else 1
    if not isfinite(target) or not 0 <= target <= 1 or not 1 <= repeats <= 120:
        raise ValueError("Expected a finite violation ratio in [0, 1] and 1 to 120 repetitions")
    env = n6.configuration()
    k8s = KubectlAdapter(env["KUBE_CONTEXT"], args.kubeconfig)
    ovs = OvsDbAdapter(lambda operation, values: n6.helper({**env, **values}, operation, capture=True).stdout)
    controller = Controller(k8s, ovs)
    defaults = yaml.safe_load((n6.ROOT / "config/defaults.yaml").read_text())
    sustained = defaults["sla"]["sustained_windows"]
    max_replicas = defaults["control"]["max_replicas"]
    if type(sustained) is not int or sustained < 1 or type(max_replicas) is not int or max_replicas < scenario.initial_replicas:
        raise ValueError("Invalid sustained_windows or max_replicas in config/defaults.yaml")
    policies = ["fixed"] if not live else list(POLICIES) if args.policy == "all" else [args.policy]
    generator = random.Random(args.seed if live else 6)
    order = []
    for repetition in range(1, repeats + 1):
        next_policies = policies.copy()
        generator.shuffle(next_policies)
        order.extend((repetition, policy) for policy in next_policies)
    if args.output:
        args.output.mkdir(mode=0o700)
        output = args.output.resolve()
    else:
        output = Path(mkdtemp(prefix="phase6-runtime.", dir=n6.ROOT))
    print(f"Evidence: {output}", flush=True)
    write_json(output / "suite.json", {
        "mode": args.command, "scenario": asdict(scenario), "policy_order": order,
        "sustained_windows": sustained, "target": target, "seed": args.seed if live else None,
        "topology": yaml.safe_load((n6.ROOT / "config/topology.yaml").read_text()),
        "versions": yaml.safe_load((n6.ROOT / "config/versions.yaml").read_text()),
    })
    rows = []
    with Path(f"/tmp/mec-experiment-{env['KIND_CLUSTER']}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for repetition, policy in order:
            target_dir = output / f"{repetition:03d}-{policy}"
            result = trial(scenario, policy, controller, env, target_dir, target,
                           sustained, max_replicas, 90, live)
            rows.append({"repetition": repetition, **result})
            write_csv(output / "summary.csv", rows, SUMMARY_FIELDS)
            print(f"{repetition:03d} {policy}: {result['status']}", flush=True)
            if result["status"] != "complete":
                print(result.get("restore_error") or result.get("error"), file=sys.stderr)
                return 1
    return 0


def main():
    args = parser().parse_args()
    try:
        if args.command == "validate-config":
            for path in args.scenario:
                scenario = load_scenario(path)
                print(f"{scenario.name}: {len(scenario.windows)} windows, "
                      f"{sum(w.seconds for w in scenario.windows)}s")
            return 0
        return run_suite(args)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, subprocess.SubprocessError, yaml.YAMLError) as error:
        print(f"Experiment runner: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
