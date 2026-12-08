from .base import Action, Observation, PolicyConfig


def decide(observation: Observation, config: PolicyConfig) -> Action:
    return Action(reason="Fixed baseline")
