from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Goal:
    name: str
    floor: int
    x: float
    y: float
    yaw: float


@dataclass
class DogState:
    x: float = 0.0
    y: float = 0.0
    yaw: float = 0.0
    battery: float = 100.0
    alpha0: Optional[float] = None
    last_imu_at: float = field(default_factory=time.monotonic)
    current_goal: Optional[Goal] = None
    stale: bool = False

    def set_origin(self, alpha: float) -> None:
        self.alpha0 = alpha
        self.x = 0.0
        self.y = 0.0
        self.yaw = 0.0

    def touch(self) -> None:
        self.last_imu_at = time.monotonic()
        self.stale = False

    def mark_stale_if_silent(self, timeout: float = 2.0) -> None:
        self.stale = (time.monotonic() - self.last_imu_at) > timeout


state = DogState()
