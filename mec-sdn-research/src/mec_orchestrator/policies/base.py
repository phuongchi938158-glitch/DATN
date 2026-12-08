from dataclasses import dataclass


@dataclass(frozen=True)
class Observation:
    violation_ratio: float
    replicas: int
    rate_kbps: int


@dataclass(frozen=True)
class PolicyConfig:
    allowed_violation_ratio: float
    high_rate_kbps: int
    max_replicas: int = 3


@dataclass(frozen=True)
class Action:
    reason: str
    replicas: int | None = None
    rate_kbps: int | None = None
