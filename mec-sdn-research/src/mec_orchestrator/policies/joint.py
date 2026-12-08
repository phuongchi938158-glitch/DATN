from . import compute, network
from .base import Action, Observation, PolicyConfig


def decide(observation: Observation, config: PolicyConfig) -> Action:
    compute_action = compute.decide(observation, config)
    network_action = network.decide(observation, config)
    return Action(
        reason=f"{compute_action.reason}. {network_action.reason}",
        replicas=compute_action.replicas,
        rate_kbps=network_action.rate_kbps,
    )
