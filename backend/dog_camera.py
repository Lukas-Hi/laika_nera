from __future__ import annotations

import logging
import os
import threading
import time
from typing import Callable, Optional

import cv2

logger = logging.getLogger(__name__)


def _open_default(idx: int):
    return cv2.VideoCapture(idx)


class DogCamera:
    """OpenCV grab loop that caches the latest frame as JPEG bytes.

    Decoupled from the real cv2.VideoCapture via `open_capture` so tests can
    inject a fake. The HTTP route just calls `latest_jpeg()`.
    """

    def __init__(
        self,
        device_index: int = 0,
        target_fps: int = 10,
        jpeg_quality: int = 80,
        open_capture: Callable[[int], object] = _open_default,
    ):
        self._idx = device_index
        self._interval = 1.0 / max(1, target_fps)
        self._quality = jpeg_quality
        self._open = open_capture
        self._cap = None
        self._lock = threading.Lock()
        self._latest: Optional[bytes] = None
        self._last_at: Optional[float] = None
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def _ensure_capture(self):
        if self._cap is None or not self._cap.isOpened():
            self._cap = self._open(self._idx)
        return self._cap

    def grab_once(self) -> bool:
        cap = self._ensure_capture()
        if not cap.isOpened():
            return False
        ok, frame = cap.read()
        if not ok or frame is None:
            return False
        encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), self._quality])
        if not encoded[0]:
            return False
        with self._lock:
            self._latest = encoded[1].tobytes()
            self._last_at = time.monotonic()
        return True

    def latest_jpeg(self) -> Optional[bytes]:
        with self._lock:
            return self._latest

    def health(self) -> dict:
        with self._lock:
            if self._last_at is None:
                return {"ok": False, "last_frame_age_ms": -1}
            age = int((time.monotonic() - self._last_at) * 1000)
            return {"ok": True, "last_frame_age_ms": age}

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="dog-camera")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                ok = self.grab_once()
                if not ok:
                    time.sleep(0.2)
                    continue
            except Exception as e:
                logger.warning("dog_camera grab error: %s", e)
                time.sleep(0.5)
            time.sleep(self._interval)


def from_env() -> "DogCamera":
    idx = int(os.environ.get("IRIUN_DEVICE_INDEX", "0"))
    fps = int(os.environ.get("DOG_CAMERA_FPS", "10"))
    return DogCamera(device_index=idx, target_fps=fps)
