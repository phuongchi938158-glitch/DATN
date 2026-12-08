from .base import Action, Observation, PolicyConfig


def decide(observation: Observation, config: PolicyConfig) -> Action:
    if observation.violation_ratio <= config.allowed_violation_ratio:
        return Action(reason="Violation within threshold")
    if 0 < observation.rate_kbps < config.high_rate_kbps:
        return Action(reason="Relax active policing", rate_kbps=config.high_rate_kbps)
    return Action(reason="No eligible policing change")
