"""Inspect and run a one-shot baseline policy on the lab."""

import argparse
from dataclasses import asdict
import json
import subprocess
import sys

import yaml

from infrastructure.ovs import n6

from .adapters.k8s import KubectlAdapter
from .adapters.ovs import OvsDbAdapter, Policing
from .controller import Controller, POLICIES
from .policies.base import PolicyConfig


def verify_policing_transaction(ovs: OvsDbAdapter, rate: int, burst: int) -> dict:
    before = ovs.snapshot()
    candidate = Policing(rate, burst)
    ovs.validate(before, candidate)
    after = ovs.inspect()
    if after != before:
        raise RuntimeError("OVS state changed during dry run")
    return {"mode": "ovs-dry-run", "before": asdict(before), "candidate": asdict(candidate), "after": asdict(after)}


def parser() -> argparse.ArgumentParser:
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("--kubeconfig", help="Lab kubeconfig; defaults to the kubectl environment")
    commands = options.add_subparsers(dest="command", required=True)
    commands.add_parser("inspect", help="Read MEC and OVS state")
    for name in ("plan", "validate", "apply"):
        command = commands.add_parser(name)
        command.add_argument("--policy", choices=sorted(POLICIES), required=True)
        command.add_argument("--violation-ratio", type=float, required=True)
        command.add_argument("--allowed-violation-ratio", type=float)
        command.add_argument("--high-rate-kbps", type=int)
        if name == "apply":
            command.add_argument("--wait-seconds", type=int, choices=range(1, 181), default=90, metavar="1–180")
            command.add_argument("--restore-after", action="store_true")
    ovs = commands.add_parser("check-ovs", help="Dry run a policing transaction and verify state is retained")
    ovs.add_argument("--rate", type=int, required=True)
    ovs.add_argument("--burst", type=int, required=True)
    return options


def config_from_args(args: argparse.Namespace) -> PolicyConfig:
    defaults = yaml.safe_load((n6.ROOT / "config/defaults.yaml").read_text())
    ratio = args.allowed_violation_ratio
    rate = args.high_rate_kbps
    if ratio is None:
        ratio = defaults["sla"]["allowed_violation_ratio"]
    if rate is None:
        rate = defaults["control"]["high_rate_kbps"]
    if type(ratio) not in (int, float) or type(rate) is not int:
        raise ValueError("Provide --allowed-violation-ratio and --high-rate-kbps or set config/defaults.yaml")
    return PolicyConfig(ratio, rate, defaults["control"]["max_replicas"])


def main() -> int:
    args = parser().parse_args()
    try:
        env = n6.configuration()

        def ovs_call(operation: str, settings: dict[str, str]) -> str:
            return n6.helper({**env, **settings}, operation, capture=True).stdout

        ovs = OvsDbAdapter(ovs_call)
        controller = Controller(KubectlAdapter(env["KUBE_CONTEXT"], args.kubeconfig), ovs)
        if args.command == "inspect":
            report = {"mode": "inspect", "state": asdict(controller.inspect())}
        elif args.command == "check-ovs":
            report = verify_policing_transaction(ovs, args.rate, args.burst)
        else:
            plan = controller.plan(args.policy, args.violation_ratio, config_from_args(args))
            report = {"mode": args.command, **asdict(plan)}
            if args.command == "validate":
                report["after"] = asdict(controller.validate(plan))
            elif args.command == "apply":
                active, final = controller.apply(plan, args.wait_seconds, args.restore_after)
                report.update(applied=asdict(active), after=asdict(final))
        print(json.dumps(report, indent=2))
        return 0
    except (KeyError, ValueError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Orchestrator: {error}", file=sys.stderr)
        if isinstance(error, subprocess.CalledProcessError) and error.stderr:
            print(error.stderr.rstrip(), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
