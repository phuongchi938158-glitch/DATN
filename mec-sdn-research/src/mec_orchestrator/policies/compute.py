from .base import Action, Observation, PolicyConfig


def decide(observation: Observation, config: PolicyConfig) -> Action:
    if observation.violation_ratio <= config.allowed_violation_ratio:
        return Action(reason="Violation within threshold")
    if observation.replicas >= config.max_replicas:
        return Action(reason="Replica ceiling reached")
    return Action(reason="Increase replicas", replicas=observation.replicas + 1)
