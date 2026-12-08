import unittest

from mec_orchestrator.adapters.k8s import DeploymentState, deployment_state
from mec_orchestrator.adapters.ovs import OvsDbAdapter, Policing
from mec_orchestrator.controller import Controller
from mec_orchestrator.policies.base import PolicyConfig


class KubernetesStateTests(unittest.TestCase):
    def test_counts_current_owned_pods_and_unique_ready_endpoints(self):
        def owner(kind, uid):
            return [{"kind": kind, "uid": uid, "controller": True}]

        def pod(uid, replica_set, **metadata):
            return {
                "kind": "Pod",
                "metadata": {"uid": uid, "ownerReferences": owner("ReplicaSet", replica_set), **metadata},
                "status": {"conditions": [{"type": "Ready", "status": "True"}]},
            }

        def endpoint(uid, **conditions):
            return {
                "conditions": {"ready": True, **conditions},
                "targetRef": {"kind": "Pod", "uid": uid},
            }

        deployment = {
            "metadata": {"uid": "d1", "generation": 2},
            "spec": {"replicas": 1},
            "status": {"readyReplicas": 1, "availableReplicas": 1, "updatedReplicas": 1, "observedGeneration": 2},
        }
        rs = {"kind": "ReplicaSet", "metadata": {"uid": "rs1", "ownerReferences": owner("Deployment", "d1")}}
        pods = [pod("p1", "rs1"), pod("p2", "other"), pod("p3", "rs1", deletionTimestamp="now")]
        slices = [
            {"endpoints": [endpoint("p1"), endpoint("p2"), endpoint("p3", terminating=True)]},
            {"endpoints": [endpoint("p1"), endpoint("expired")]},
        ]
        state = deployment_state(deployment, [rs, *pods], slices)
        self.assertEqual(state.ready_endpoints, 1)
        self.assertEqual(state.terminating_pods, 1)
        self.assertFalse(state.converged)


class FakeK8s:
    def __init__(self):
        self.replicas = 1
        self.validation = []

    def inspect(self):
        n = self.replicas
        return DeploymentState(n, n, n, n, n, 0)

    def scale(self, expected, desired):
        if self.replicas != expected:
            raise RuntimeError("replicas drifted")
        self.replicas = desired

    def validate_scale(self, expected, desired):
        self.validation.append((expected, desired))


class FakeOvs:
    def __init__(self):
        self.state = Policing(100, 10)
        self.validation = []
        self.fail = False

    def inspect(self):
        return self.state

    snapshot = inspect

    def validate(self, expected, desired):
        self.validation.append((expected, desired))

    def apply(self, expected, desired):
        if self.state != expected:
            raise RuntimeError("OVS drifted")
        self.state = desired
        if self.fail and desired.rate_kbps == 1000:
            raise RuntimeError("readback timed out after commit")

    restore = apply

    def verify(self, desired):
        return self.state == desired


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.k8s = FakeK8s()
        self.ovs = FakeOvs()
        self.controller = Controller(self.k8s, self.ovs)
        self.config = PolicyConfig(0.05, 1000)

    def test_joint_dry_run_checks_both_adapters_without_changes(self):
        plan = self.controller.plan("joint", 0.4, self.config)
        self.assertEqual(self.controller.validate(plan), plan.before)
        self.assertEqual(self.k8s.validation, [(1, 2)])
        self.assertEqual(self.ovs.validation, [(Policing(100, 10), Policing(1000, 10))])

    def test_joint_apply_observes_and_restores_both_actuators(self):
        plan = self.controller.plan("joint", 0.4, self.config)
        applied, final = self.controller.apply(plan, 1, restore_after=True)
        self.assertEqual(applied.deployment.ready, 2)
        self.assertEqual(applied.policing, Policing(1000, 10))
        self.assertEqual(final, plan.before)

    def test_actuator_error_after_commit_rolls_back_both_changes(self):
        plan = self.controller.plan("joint", 0.4, self.config)
        self.ovs.fail = True
        with self.assertRaisesRegex(RuntimeError, "readback timed out"):
            self.controller.apply(plan, 1)
        self.assertEqual(self.controller.inspect(), plan.before)

    def test_stale_plan_leaves_other_actor_change_intact(self):
        plan = self.controller.plan("joint", 0.4, self.config)
        self.k8s.scale(1, 3)
        with self.assertRaisesRegex(RuntimeError, "changed after planning"):
            self.controller.apply(plan, 1)
        self.assertEqual(self.k8s.replicas, 3)
        self.assertEqual(self.ovs.state, plan.before.policing)

    def test_rejects_non_finite_ratio(self):
        with self.assertRaises(ValueError):
            self.controller.plan("fixed", float("nan"), self.config)


class OvsAdapterTests(unittest.TestCase):
    def test_dry_run_forwards_expected_and_desired_values(self):
        calls = []

        def run(operation, settings):
            calls.append((operation, settings))
            return "0\n0\n"

        adapter = OvsDbAdapter(run)
        state = adapter.inspect()
        adapter.validate(state, Policing(1000, 100))
        self.assertEqual(state, Policing(0, 0))
        self.assertEqual(calls[-1], ("police-dry-run", {
            "EXPECTED_RATE": "0", "EXPECTED_BURST": "0", "RATE": "1000", "BURST": "100",
        }))
