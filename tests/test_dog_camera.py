import numpy as np
import pytest
from backend.dog_camera import DogCamera


class FakeCapture:
    def __init__(self, frames):
        self._frames = list(frames)
        self.opened = True

    def isOpened(self): return self.opened
    def read(self):
        if not self._frames:
            return False, None
        return True, self._frames.pop(0)
    def release(self): self.opened = False


def _blue_frame(w=320, h=240):
    f = np.zeros((h, w, 3), dtype=np.uint8)
    f[:, :, 0] = 200
    return f


def test_camera_caches_latest_frame_as_jpeg():
    cam = DogCamera(open_capture=lambda idx: FakeCapture([_blue_frame()]))
    cam.grab_once()
    jpeg = cam.latest_jpeg()
    assert jpeg is not None
    assert jpeg[:3] == b"\xff\xd8\xff"  # JPEG SOI


def test_camera_health_reports_age():
    cam = DogCamera(open_capture=lambda idx: FakeCapture([_blue_frame()]))
    cam.grab_once()
    h = cam.health()
    assert h["ok"] is True
    assert 0 <= h["last_frame_age_ms"] < 5000


def test_camera_health_when_no_frames():
    cam = DogCamera(open_capture=lambda idx: FakeCapture([]))
    h = cam.health()
    assert h["ok"] is False
