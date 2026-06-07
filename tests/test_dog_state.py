import math
import time
import pytest
from backend.dog_state import DogState


def test_initial_state_is_zeroed():
    s = DogState()
    assert s.x == 0.0
    assert s.y == 0.0
    assert s.yaw == 0.0
    assert s.battery == 100.0
    assert s.stale is False
    assert s.alpha0 is None
    assert s.current_goal is None


def test_set_origin_locks_alpha0_and_zeros_position():
    s = DogState()
    s.x = 5.0
    s.y = 3.0
    s.set_origin(alpha=90.0)
    assert s.alpha0 == 90.0
    assert s.x == 0.0
    assert s.y == 0.0
    assert s.yaw == 0.0


def test_mark_stale_after_silent_timeout():
    s = DogState()
    s.last_imu_at = time.monotonic() - 5.0
    s.mark_stale_if_silent(timeout=2.0)
    assert s.stale is True


def test_mark_stale_stays_false_when_recent():
    s = DogState()
    s.last_imu_at = time.monotonic() - 0.5
    s.mark_stale_if_silent(timeout=2.0)
    assert s.stale is False
