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


def _walk_trace(n_steps: int, fs: int = 20, step_period_s: float = 0.6):
    """Synthesize a 1D accel magnitude trace with N visible step peaks."""
    samples_per_step = int(fs * step_period_s)
    trace = []
    for i in range(n_steps * samples_per_step):
        phase = (i % samples_per_step) / samples_per_step
        a = 2.0 * math.sin(2 * math.pi * phase)
        trace.append(a)
    return trace


def test_step_detector_counts_steps():
    s = DogState()
    s.set_origin(alpha=0.0)
    fs = 20
    dt = 1.0 / fs
    now = 0.0
    # Warmup the running-mean buffer with neutral samples first.
    for _ in range(40):
        s.ingest_imu(alpha=0.0, ax=0.0, ay=0.0, az=9.81, now=now)
        now += dt
    # Then play the 5-step walk trace.
    trace = _walk_trace(n_steps=5)
    for a in trace:
        s.ingest_imu(alpha=0.0, ax=0.0, ay=0.0, az=9.81 + a, now=now)
        now += dt
    assert s.x > 5 * 0.55, f"too few steps detected: x={s.x}"
    assert s.x < 5 * 0.70, f"too many steps detected: x={s.x}"
    assert abs(s.y) < 0.1


def test_no_steps_no_movement():
    s = DogState()
    s.set_origin(alpha=0.0)
    now = 0.0
    dt = 0.05
    for _ in range(200):
        s.ingest_imu(alpha=0.0, ax=0.0, ay=0.0, az=9.81, now=now)
        now += dt
    assert s.x == 0.0
    assert s.y == 0.0


def test_yaw_follows_compass():
    s = DogState()
    s.set_origin(alpha=0.0)
    now = 0.0
    dt = 0.05
    s.ingest_imu(alpha=90.0, ax=0.0, ay=0.0, az=9.81, now=now)
    now += dt
    assert s.yaw > 0
    for _ in range(50):
        s.ingest_imu(alpha=90.0, ax=0.0, ay=0.0, az=9.81, now=now)
        now += dt
    assert abs(s.yaw - math.radians(90)) < 0.05
