from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Policing:
    rate_kbps: int
    burst_kbit: int

    def __post_init__(self):
        for value in (self.rate_kbps, self.burst_kbit):
            if type(value) is not int or not 0 <= value <= 2**31 - 1:
                raise ValueError("OVS rate and burst must be nonnegative 32-bit integers")


class OvsAdapter(Protocol):
    def inspect(self) -> Policing: ...
    def snapshot(self) -> Policing: ...
    def validate(self, expected: Policing, desired: Policing) -> None: ...
    def apply(self, expected: Policing, desired: Policing) -> None: ...
    def verify(self, desired: Policing) -> bool: ...
    def restore(self, expected: Policing, snapshot: Policing) -> None: ...


class OvsDbAdapter:
    """Drive the existing lab-owned OVS helper using atomic OVSDB transactions."""

    def __init__(self, run: Callable[[str, dict[str, str]], str]):
        self.run = run

    def inspect(self) -> Policing:
        rate, burst = self.run("police-read", {}).split()
        return Policing(int(rate), int(burst))

    def snapshot(self) -> Policing:
        return self.inspect()

    def _change(self, operation: str, expected: Policing, desired: Policing) -> None:
        self.run(operation, {
            "EXPECTED_RATE": str(expected.rate_kbps),
            "EXPECTED_BURST": str(expected.burst_kbit),
            "RATE": str(desired.rate_kbps),
            "BURST": str(desired.burst_kbit),
        })

    def validate(self, expected: Policing, desired: Policing) -> None:
        self._change("police-dry-run", expected, desired)

    def apply(self, expected: Policing, desired: Policing) -> None:
        self._change("police-set", expected, desired)

    def verify(self, desired: Policing) -> bool:
        return self.inspect() == desired

    def restore(self, expected: Policing, snapshot: Policing) -> None:
        self.apply(expected, snapshot)
