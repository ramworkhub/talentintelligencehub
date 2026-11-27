from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Protocol

from hiring.core.config import SimulationSettings


class Clock(Protocol):
    def now(self) -> datetime: ...

    def advance(self, delta: timedelta) -> None: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)

    def advance(self, delta: timedelta) -> None:  # pragma: no cover - real clock ignores
        return None


class FrozenClock:
    """Deterministic clock for simulation tests: time only moves when told to."""

    def __init__(self, at: datetime) -> None:
        self._now = at

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        self._now += delta


class ScaledClock:
    """Real time multiplied by a speed factor, anchored at creation."""

    def __init__(self, speed: float = 1.0) -> None:
        self._speed = max(speed, 0.001)
        self._anchor = datetime.now(UTC)
        self._offset = timedelta(0)

    def now(self) -> datetime:
        elapsed = datetime.now(UTC) - self._anchor
        return self._anchor + elapsed * self._speed + self._offset

    def advance(self, delta: timedelta) -> None:
        self._offset += delta


def build_clock(cfg: SimulationSettings) -> Clock:
    if cfg.clock_mode == "frozen":
        at = datetime.fromisoformat(cfg.frozen_at) if cfg.frozen_at else datetime.now(UTC)
        return FrozenClock(at if at.tzinfo else at.replace(tzinfo=UTC))
    if cfg.clock_mode == "accelerated":
        return ScaledClock(cfg.speed)
    return SystemClock()
