from __future__ import annotations

import math
import os
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Optional


STEP_M = float(os.environ.get("DOG_STEP_M", "0.6"))
YAW_SMOOTH = 0.3
STEP_REFRACTORY_S = 0.35
STEP_HI = 1.2
STEP_LO = -1.2
ACCEL_WIN = 20


def _wrap_to_pi(rad: float) -> float:
    return ((rad + math.pi) % (2 * math.pi)) - math.pi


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

    _accel_buf: deque = field(default_factory=lambda: deque(maxlen=ACCEL_WIN))
    _last_step_at: float = 0.0
    _above_hi: bool = False

    def set_origin(self, alpha: float) -> None:
        self.alpha0 = alpha
        self.x = 0.0
        self.y = 0.0
        self.yaw = 0.0
        self._accel_buf.clear()
        self._above_hi = False
        self._last_step_at = 0.0

    def touch(self) -> None:
        self.last_imu_at = time.monotonic()
        self.stale = False

    def mark_stale_if_silent(self, timeout: float = 2.0) -> None:
        self.stale = (time.monotonic() - self.last_imu_at) > timeout

    def ingest_imu(
        self,
        alpha: float,
        ax: float,
        ay: float,
        az: float,
        now: Optional[float] = None,
    ) -> None:
        """One IMU sample from the phone. Updates pose using pedometer math.

        `now` defaults to time.monotonic() — passing it explicitly lets tests
        advance synthetic time (a 20 Hz sample loop in a tight test loop would
        otherwise defeat the time-based step refractory).
        """
        if now is None:
            now = time.monotonic()
        self.last_imu_at = now
        self.stale = False

        if self.alpha0 is None:
            self.alpha0 = alpha
        yaw_target = _wrap_to_pi(math.radians(alpha - self.alpha0))
        self.yaw = _wrap_to_pi(self.yaw + YAW_SMOOTH * _wrap_to_pi(yaw_target - self.yaw))

        mag = math.sqrt(ax * ax + ay * ay + az * az) - 9.81
        self._accel_buf.append(mag)
        if len(self._accel_buf) < self._accel_buf.maxlen:
            return
        mean = sum(self._accel_buf) / len(self._accel_buf)
        detr = mag - mean

        cooled = (now - self._last_step_at) > STEP_REFRACTORY_S
        if self._above_hi:
            if detr < STEP_LO:
                self._above_hi = False
                if cooled:
                    self._last_step_at = now
                    self.x += STEP_M * math.cos(self.yaw)
                    self.y += STEP_M * math.sin(self.yaw)
        else:
            if detr > STEP_HI:
                self._above_hi = True


state = DogState()
