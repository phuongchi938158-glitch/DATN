"""One-shot orchestration with preconditions, convergence checks and rollback."""

from dataclasses import dataclass
from math import isfinite
from time import monotonic, sleep

from .adapters.k8s import DeploymentState, K8sAdapter
from .adapters.ovs import OvsAdapter, Policing
from .policies import compute, fixed, joint, network
from .policies.base import Action, Observation, PolicyConfig

POLICIES = {"fixed": fixed, "compute": compute, "network": network, "joint": joint}


@dataclass(frozen=True)
class Snapshot:
    deployment: DeploymentState
    policing: Policing


@dataclass(frozen=True)
class Plan:
    policy: str
    observation: Observation
    before: Snapshot
    action: Action


class Controller:
    def __init__(self, k8s: K8sAdapter, ovs: OvsAdapter):
        self.k8s = k8s
        self.ovs = ovs

    def inspect(self) -> Snapshot:
        return Snapshot(self.k8s.inspect(), self.ovs.snapshot())

    def plan(self, policy: str, violation: float, config: PolicyConfig) -> Plan:
        for value in (violation, config.allowed_violation_ratio):
            if not isfinite(value) or not 0 <= value <= 1:
                raise ValueError("Violation ratios must be finite and in [0, 1]")
        if config.max_replicas < 1 or not 1 <= config.high_rate_kbps <= 2**31 - 1:
            raise ValueError("Invalid replica ceiling or maximum OVS rate")
        before = self.inspect()
        observation = Observation(violation, before.deployment.desired, before.policing.rate_kbps)
        return Plan(policy, observation, before, POLICIES[policy].decide(observation, config))

    def _check(self, plan: Plan) -> None:
        if not plan.before.deployment.converged:
            raise RuntimeError("MEC must have a stable Deployment and Ready endpoints")
        if self.inspect() != plan.before:
            raise RuntimeError("MEC or OVS state changed after planning")

    @staticmethod
    def _policing(plan: Plan) -> Policing | None:
        if plan.action.rate_kbps is None:
            return None
        return Policing(plan.action.rate_kbps, plan.before.policing.burst_kbit)

    def validate(self, plan: Plan) -> Snapshot:
        self._check(plan)
        desired_policing = self._policing(plan)
        if plan.action.replicas is not None:
            self.k8s.validate_scale(plan.before.deployment.desired, plan.action.replicas)
        if desired_policing is not None:
            self.ovs.validate(plan.before.policing, desired_policing)
        after = self.inspect()
        if after != plan.before:
            raise RuntimeError("Runtime changed during server-side dry run")
        return after

    def wait_ready(self, desired: int, wait_seconds: float) -> DeploymentState:
        deadline = monotonic() + wait_seconds
        while True:
            state = self.k8s.inspect()
            if state.desired != desired:
                raise RuntimeError(f"MEC reports {state.desired} replicas instead of {desired}")
            if state.converged:
                return state
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError(f"MEC did not converge to {desired} Ready replicas: {state}")
            sleep(min(2, remaining))

    def _restore(self, plan: Plan, replicas: int | None, policing: Policing | None,
                 wait_seconds: float) -> Snapshot:
        failures = []
        if policing is not None:
            try:
                current = self.ovs.inspect()
                if current != plan.before.policing:
                    if current != policing:
                        raise RuntimeError("OVS drifted outside the planned state")
                    self.ovs.restore(policing, plan.before.policing)
                if not self.ovs.verify(plan.before.policing):
                    raise RuntimeError("OVS rollback readback differs from snapshot")
            except Exception as error:
                failures.append(f"OVS rollback: {error}")
        if replicas is not None:
            try:
                baseline = plan.before.deployment.desired
                current = self.k8s.inspect().desired
                if current != baseline:
                    if current != replicas:
                        raise RuntimeError("Deployment replica count drifted outside the planned state")
                    self.k8s.scale(replicas, baseline)
                self.wait_ready(baseline, wait_seconds)
            except Exception as error:
                failures.append(f"Kubernetes rollback: {error}")
        if failures:
            raise RuntimeError("; ".join(failures))
        final = self.inspect()
        if replicas is not None and (
            final.deployment.desired != plan.before.deployment.desired or not final.deployment.converged
        ):
            raise RuntimeError("MEC changed while verifying rollback")
        if policing is not None and final.policing != plan.before.policing:
            raise RuntimeError("OVS changed while verifying rollback")
        return final

    def apply(self, plan: Plan, wait_seconds: float, restore_after: bool = False) -> tuple[Snapshot, Snapshot]:
        self._check(plan)
        replicas = plan.action.replicas
        policing = self._policing(plan)
        attempted_replicas = None
        attempted_policing = None
        try:
            if replicas is not None:
                attempted_replicas = replicas
                self.k8s.scale(plan.before.deployment.desired, replicas)
            if policing is not None:
                attempted_policing = policing
                self.ovs.apply(plan.before.policing, policing)
            state = self.wait_ready(replicas or plan.before.deployment.desired, wait_seconds)
            observed_policing = self.ovs.inspect()
            if observed_policing != (policing or plan.before.policing):
                raise RuntimeError("OVS readback differs from the expected state")
            applied = Snapshot(state, observed_policing)
        except (Exception, KeyboardInterrupt) as error:
            try:
                self._restore(plan, attempted_replicas, attempted_policing, wait_seconds)
            except Exception as rollback_error:
                raise RuntimeError(f"Apply failed: {error}; rollback failed: {rollback_error}") from error
            raise
        if restore_after:
            return applied, self._restore(plan, attempted_replicas, attempted_policing, wait_seconds)
        return applied, applied
