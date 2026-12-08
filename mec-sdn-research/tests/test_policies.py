import unittest

from mec_orchestrator.policies import compute, fixed, joint, network
from mec_orchestrator.policies.base import Observation, PolicyConfig


class BaselineTests(unittest.TestCase):
    config = PolicyConfig(allowed_violation_ratio=0.05, high_rate_kbps=1000)

    def test_action_by_policy(self):
        observation = Observation(violation_ratio=0.4, replicas=1, rate_kbps=200)
        for policy, expected in [
            (fixed, (None, None)),
            (compute, (2, None)),
            (network, (None, 1000)),
            (joint, (2, 1000)),
        ]:
            with self.subTest(policy=policy.__name__):
                action = policy.decide(observation, self.config)
                self.assertEqual((action.replicas, action.rate_kbps), expected)

    def test_disabled_policing_stays_disabled(self):
        action = joint.decide(Observation(0.4, 1, 0), self.config)
        self.assertEqual(action.replicas, 2)
        self.assertIsNone(action.rate_kbps)

    def test_threshold_is_inclusive(self):
        action = joint.decide(Observation(0.05, 1, 200), self.config)
        self.assertEqual((action.replicas, action.rate_kbps), (None, None))

    def test_replica_ceiling(self):
        action = compute.decide(Observation(0.4, 3, 0), self.config)
        self.assertIsNone(action.replicas)
