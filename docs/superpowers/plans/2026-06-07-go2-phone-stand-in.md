# Go2 Phone-Stand-In Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make an Android phone act as a live Go2 stand-in (camera via Iriun, IMU via a browser page) so the demo shows an honest end-to-end loop, and the same code path will hit the real Go2 at HOIV by flipping `GO2_WS_URL`.

**Architecture:** A new `dog_state.py` module is the in-memory single source of truth for the simulated dog's pose; phone-side `dog.html` streams `DeviceOrientationEvent` + `DeviceMotionEvent` over `/ws/dog/imu`; pedometer-style step detection updates `(x, y, yaw)`. `dog_camera.py` grabs Iriun frames via OpenCV and exposes `/dog/latest.jpg` (matches Go2's HTTP camera contract). A new `Go2Client` class refactor of `go2_client.py` holds a persistent Foxglove WebSocket connection. The P3 stretch adds `foxglove_sim.py`, an in-process Foxglove WebSocket Protocol v1 server on `:8765` that `go2_client` connects to identically to the real robot.

**Tech Stack:** FastAPI (existing), `websockets==16.0` (already installed) for inbound/outbound Foxglove WS, `opencv-python` (new dep) for Iriun frame grab, vanilla browser JS for `dog.html` (no framework).

**Reference spec:** `docs/superpowers/specs/2026-06-07-go2-phone-stand-in-design.md`

---

## File Map

**Create:**
- `backend/dog_state.py` — `DogState` dataclass + pedometer-style IMU integration + stale-tracker.
- `backend/dog_camera.py` — Background OpenCV grab loop on Iriun virtual webcam; caches latest JPEG.
- `backend/foxglove_sim.py` — *(P3, Task 6+)* In-process Foxglove WebSocket Protocol v1 server.
- `frontend/dog.html` — Phone-side page: permissions UI, sensor stream, goal banner.
- `tests/test_dog_state.py` — Unit tests for pose math and stale flag.
- `tests/test_dog_camera.py` — Unit test for JPEG caching with a fake capture.
- `tests/test_foxglove_sim.py` — *(P3)* Round-trip CDR test against `go2_client._encode_pose_stamped`.

**Modify:**
- `backend/main.py` — Add `/dog/latest.jpg`, `/dog/health`, `/ws/dog/imu`, `/ws/dog/goal` routes; lifespan starts `dog_camera` + (opt) `foxglove_sim`; create singleton `Go2Client` in `app.state`; broadcast dog state on `/ws/display`.
- `backend/go2_client.py` — Refactor to `Go2Client` class with persistent connection + queue; preserve `send_navigation_goal()` function as compatibility shim so existing tests pass.
- `frontend/index.html (?view=signage)` — Add camera PiP `<img>` and dog dot on LiDAR map canvas; read dog state from existing display WS.
- `requirements.txt` — Add `opencv-python==4.10.0.84`.
- `README.md` — "Demo modes" section.

**Cut lines:**
- After Task 5 = P2 demo complete + mergeable (~3 h elapsed). **Ship here if behind by 13:00.**
- Tasks 6–8 = P3 stretch. Begin only if Task 5 is green by ~12:30.

---

## Task 1 — `dog_state.py` core: dataclass + origin/stale + WS endpoint

**Files:**
- Create: `backend/dog_state.py`
- Create: `tests/test_dog_state.py`
- Modify: `backend/main.py` (add `/ws/dog/imu` endpoint + import)

- [ ] **Step 1.1: Write failing test for `DogState` defaults and `set_origin`**

Create `tests/test_dog_state.py`:

```python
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
```

- [ ] **Step 1.2: Run test to verify it fails**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && pytest tests/test_dog_state.py -v
```

Expected: collection error `ModuleNotFoundError: No module named 'backend.dog_state'`.

- [ ] **Step 1.3: Create minimal `backend/dog_state.py`**

```python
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
    yaw: float = 0.0           # radians, on map frame
    battery: float = 100.0     # percent
    alpha0: Optional[float] = None  # compass offset captured at "Set origin"
    last_imu_at: float = field(default_factory=time.monotonic)
    current_goal: Optional[Goal] = None
    stale: bool = False

    def set_origin(self, alpha: float) -> None:
        self.alpha0 = alpha
        self.x = 0.0
        self.y = 0.0
        self.yaw = 0.0


state = DogState()
```

- [ ] **Step 1.4: Run test to verify it passes**

```bash
pytest tests/test_dog_state.py -v
```

Expected: 2 passed.

- [ ] **Step 1.5: Write failing test for stale tracking**

Append to `tests/test_dog_state.py`:

```python
def test_mark_stale_after_silent_timeout():
    s = DogState()
    s.last_imu_at = time.monotonic() - 5.0  # 5 seconds ago
    s.mark_stale_if_silent(timeout=2.0)
    assert s.stale is True


def test_mark_stale_stays_false_when_recent():
    s = DogState()
    s.last_imu_at = time.monotonic() - 0.5
    s.mark_stale_if_silent(timeout=2.0)
    assert s.stale is False
```

- [ ] **Step 1.6: Run, see fail**

```bash
pytest tests/test_dog_state.py -v
```

Expected: 2 fails — `AttributeError: 'DogState' object has no attribute 'mark_stale_if_silent'`.

- [ ] **Step 1.7: Add `mark_stale_if_silent` and `touch`**

Add to `DogState` class in `backend/dog_state.py`:

```python
    def touch(self) -> None:
        self.last_imu_at = time.monotonic()
        self.stale = False

    def mark_stale_if_silent(self, timeout: float = 2.0) -> None:
        self.stale = (time.monotonic() - self.last_imu_at) > timeout
```

- [ ] **Step 1.8: Run, all 4 pass**

```bash
pytest tests/test_dog_state.py -v
```

Expected: 4 passed.

- [ ] **Step 1.9: Add `/ws/dog/imu` endpoint to `backend/main.py`**

After the existing `/ws/display` block (around line 117 in `backend/main.py`), add:

```python
# ── Dog stand-in (phone IMU) ──────────────────────────────────────────────────

from backend.dog_state import state as _dog_state


@app.websocket("/ws/dog/imu")
async def dog_imu_ws(ws: WebSocket):
    """Phone-side dog.html streams DeviceMotion + DeviceOrientation samples here."""
    await ws.accept()
    try:
        while True:
            msg = await ws.receive_json()
            kind = msg.get("type")
            if kind == "origin":
                _dog_state.set_origin(float(msg["alpha"]))
            elif kind == "imu":
                _dog_state.touch()
                # Full pedometer math lands in Task 3. For now just track liveness + yaw.
                if msg.get("alpha") is not None and _dog_state.alpha0 is not None:
                    import math
                    yaw_deg = float(msg["alpha"]) - _dog_state.alpha0
                    _dog_state.yaw = math.radians(((yaw_deg + 180) % 360) - 180)
    except WebSocketDisconnect:
        pass
```

- [ ] **Step 1.10: Verify main.py still boots**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && python -c "from backend.main import app; print('ok', len(app.routes))"
```

Expected: `ok <N>` where N > existing route count.

- [ ] **Step 1.11: Create skeleton `frontend/dog.html`**

Create `frontend/dog.html`:

```html
<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<title>Laika — dog stand-in</title>
<style>
  html, body { margin:0; height:100%; background:#07090e; color:#f8fafc;
               font-family: -apple-system, system-ui, sans-serif; }
  body { display:flex; flex-direction:column; align-items:center; padding:24px; gap:16px; }
  button { background:#fa9740; color:#07090e; border:0; padding:14px 22px;
           font-size:16px; font-weight:700; border-radius:10px; }
  button:disabled { background:#444; color:#888; }
  .banner { font-size:28px; font-weight:700; text-align:center; line-height:1.3;
            margin-top:30vh; min-height:80px; }
  .status { font-size:12px; color:#64748b; margin-top:auto; padding:12px;
            text-align:center; line-height:1.5; }
</style>
</head>
<body>
  <button id="grant">Grant sensors</button>
  <button id="origin" disabled>Set origin (face the door)</button>
  <div class="banner" id="banner">Waiting…</div>
  <div class="status" id="status">disconnected</div>

<script>
(() => {
  const $b = document.getElementById('banner');
  const $s = document.getElementById('status');
  const $g = document.getElementById('grant');
  const $o = document.getElementById('origin');

  let alpha = null, beta = null, gamma = null;
  let ax = 0, ay = 0, az = 0;
  let ws = null;        // outbound IMU
  let goalWs = null;    // inbound goal banner
  let connected = false;

  function openImuWs() {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    ws = new WebSocket(`${proto}://${location.host}/ws/dog/imu`);
    ws.onopen = () => { connected = true; $s.textContent = 'connected'; };
    ws.onclose = () => { connected = false; $s.textContent = 'disconnected — reconnecting'; setTimeout(openImuWs, 1000); };
  }

  function openGoalWs() {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    goalWs = new WebSocket(`${proto}://${location.host}/ws/dog/goal`);
    goalWs.onmessage = (e) => {
      try {
        const m = JSON.parse(e.data);
        if (m.type === 'goal') {
          $b.innerHTML = `🦴 Heading to <b>${m.name}</b><br><small>Floor ${m.floor}</small>`;
        }
      } catch {}
    };
    goalWs.onclose = () => setTimeout(openGoalWs, 1000);
  }

  // Goal WS opens immediately; IMU WS opens after sensor permission grant.
  openGoalWs();

  async function grant() {
    try {
      if (typeof DeviceOrientationEvent !== 'undefined' &&
          typeof DeviceOrientationEvent.requestPermission === 'function') {
        await DeviceOrientationEvent.requestPermission();
      }
      if (typeof DeviceMotionEvent !== 'undefined' &&
          typeof DeviceMotionEvent.requestPermission === 'function') {
        await DeviceMotionEvent.requestPermission();
      }
    } catch (err) { console.warn(err); }

    window.addEventListener('deviceorientationabsolute', (e) => {
      alpha = e.alpha; beta = e.beta; gamma = e.gamma;
    }, true);
    window.addEventListener('deviceorientation', (e) => {
      if (alpha === null) { alpha = e.alpha; beta = e.beta; gamma = e.gamma; }
    }, true);
    window.addEventListener('devicemotion', (e) => {
      const g = e.accelerationIncludingGravity || {};
      ax = g.x || 0; ay = g.y || 0; az = g.z || 0;
    }, true);

    $g.disabled = true;
    $o.disabled = false;
    openImuWs();

    setInterval(() => {
      if (connected && ws && ws.readyState === 1 && alpha !== null) {
        ws.send(JSON.stringify({ type: 'imu', alpha, beta, gamma, ax, ay, az, t: Date.now() }));
      }
    }, 50);  // 20 Hz
  }

  function setOrigin() {
    if (alpha === null || !connected) return;
    ws.send(JSON.stringify({ type: 'origin', alpha }));
    $b.textContent = 'Ready';
  }

  $g.addEventListener('click', grant);
  $o.addEventListener('click', setOrigin);
})();
</script>
</body>
</html>
```

- [ ] **Step 1.12: Smoke-test the page is reachable**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && python -c "
from fastapi.testclient import TestClient
import os
os.environ.setdefault('ELEVENLABS_API_KEY','x')
os.environ.setdefault('ELEVENLABS_AGENT_ID','x')
from backend.main import app
c = TestClient(app)
r = c.get('/static/dog.html')
print(r.status_code, len(r.text))
"
```

Expected: `200 <large number>`.

- [ ] **Step 1.13: Commit**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && \
git add backend/dog_state.py tests/test_dog_state.py backend/main.py frontend/dog.html && \
git commit -m "feat(dog): DogState module + /ws/dog/imu endpoint + phone-side skeleton"
```

---

## Task 2 — `dog_camera.py` + Iriun → `/dog/latest.jpg` + signage PiP

**Files:**
- Create: `backend/dog_camera.py`
- Create: `tests/test_dog_camera.py`
- Modify: `backend/main.py` (routes + lifespan start), `requirements.txt`, `frontend/index.html (?view=signage)`

- [ ] **Step 2.1: Add `opencv-python` to `requirements.txt`**

Append after the `firecrawl-py` line:

```
opencv-python==4.10.0.84
```

- [ ] **Step 2.2: Install it**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && pip install opencv-python==4.10.0.84
```

Expected: clean install, `Successfully installed opencv-python-4.10.0.84` (or "already satisfied" on rerun).

- [ ] **Step 2.3: Write failing test for `DogCamera.latest_jpeg`**

Create `tests/test_dog_camera.py`:

```python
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
```

- [ ] **Step 2.4: Run, see fail**

```bash
pytest tests/test_dog_camera.py -v
```

Expected: `ModuleNotFoundError: No module named 'backend.dog_camera'`.

- [ ] **Step 2.5: Implement `backend/dog_camera.py`**

```python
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
```

- [ ] **Step 2.6: Run, 3 pass**

```bash
pytest tests/test_dog_camera.py -v
```

Expected: 3 passed.

- [ ] **Step 2.7: Wire `/dog/latest.jpg` and `/dog/health` into `backend/main.py`**

After the existing dog imports block (added in Task 1), add:

```python
from fastapi.responses import Response
from backend.dog_camera import DogCamera, from_env as _dog_camera_from_env

_dog_camera: Optional[DogCamera] = None


@app.get("/dog/latest.jpg")
async def dog_latest_jpg():
    if _dog_camera is None:
        return Response(status_code=503)
    jpg = _dog_camera.latest_jpeg()
    if jpg is None:
        return Response(status_code=503)
    return Response(content=jpg, media_type="image/jpeg",
                    headers={"Cache-Control": "no-store"})


@app.get("/dog/health")
async def dog_health():
    if _dog_camera is None:
        return {"ok": False, "last_frame_age_ms": -1, "reason": "camera not started"}
    return _dog_camera.health()
```

Then modify the existing `lifespan` function in `backend/main.py` to start the camera. Find:

```python
    yield
```

and replace the whole `lifespan` body with:

```python
@asynccontextmanager
async def lifespan(app_: FastAPI):
    global _dog_camera
    base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    webhook_url = f"{base}/webhook/firecrawl-monitor" if base else ""
    if not base:
        logger.info(
            "PUBLIC_BASE_URL not set — monitor created without webhook. "
            "Set PUBLIC_BASE_URL (e.g. ngrok URL) to receive change events."
        )
    asyncio.get_event_loop().run_in_executor(
        None, firecrawl_service.setup_monitor, webhook_url
    )

    if os.environ.get("DOG_CAMERA_ENABLED", "1") == "1":
        try:
            _dog_camera = _dog_camera_from_env()
            _dog_camera.start()
            logger.info("dog_camera started (device %s)", _dog_camera._idx)
        except Exception as e:
            logger.warning("dog_camera failed to start: %s", e)
            _dog_camera = None

    yield

    if _dog_camera is not None:
        _dog_camera.stop()
```

- [ ] **Step 2.8: Verify endpoints register (camera disabled for tests)**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && DOG_CAMERA_ENABLED=0 python -c "
import os
os.environ.setdefault('ELEVENLABS_API_KEY','x'); os.environ.setdefault('ELEVENLABS_AGENT_ID','x')
from fastapi.testclient import TestClient
from backend.main import app
with TestClient(app) as c:
    print('health', c.get('/dog/health').json())
    print('jpg', c.get('/dog/latest.jpg').status_code)
"
```

Expected: `health {'ok': False, ...}` and `jpg 503`.

- [ ] **Step 2.9: Add PiP `<img>` to `frontend/index.html` (signage view only)**

The signage page is `frontend/index.html?view=signage`; body class `view-signage` toggles its layout. The PiP must only render in signage mode (hidden in `view-doorbell`).

Find the closing `</body>` tag in `frontend/index.html` and insert just before it:

```html
<!-- Dog stand-in camera PiP (Task 2) — signage-only -->
<div id="dogPip" class="signage-view" style="
  position:fixed; right:24px; bottom:24px; width:200px; height:150px;
  border:2px solid rgba(250,151,64,0.35); border-radius:12px; overflow:hidden;
  background:#000; box-shadow:0 8px 24px rgba(0,0,0,0.5); z-index:1000;">
  <img id="dogPipImg" alt="dog camera"
       style="width:100%; height:100%; object-fit:cover;"
       src="/dog/latest.jpg">
  <div style="position:absolute; left:8px; top:6px; color:#fa9740;
              font:600 11px 'Plus Jakarta Sans',sans-serif; letter-spacing:0.5px;">
    LAIKA · LIVE
  </div>
</div>
<script>
  (function pollDogCam(){
    // The existing CSS rule `body.view-doorbell .signage-view { display: none }`
    // automatically hides the PiP on the doorbell page.
    if (!document.body.classList.contains('view-signage')) return;
    const img = document.getElementById('dogPipImg');
    let bust = 0;
    setInterval(() => {
      bust = (bust + 1) % 100000;
      img.src = '/dog/latest.jpg?b=' + bust;
    }, 200);
  })();
</script>
```

- [ ] **Step 2.10: Run full test suite, nothing broken**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && pytest -q
```

Expected: all tests pass (pre-existing + new ones from Tasks 1–2).

- [ ] **Step 2.11: Commit**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && \
git add backend/dog_camera.py tests/test_dog_camera.py backend/main.py \
        requirements.txt frontend/index.html (?view=signage) && \
git commit -m "feat(dog): camera grabber + /dog/latest.jpg + signage PiP"
```

---

## Task 3 — Step detector + position broadcast + LiDAR dot

**Files:**
- Modify: `backend/dog_state.py` (add `ingest_imu` with step detector)
- Modify: `tests/test_dog_state.py` (add step detector tests)
- Modify: `backend/main.py` (use `ingest_imu` in the WS handler; broadcast `dog_state` on `/ws/display`)
- Modify: `frontend/index.html (?view=signage)` (render dog dot on the LiDAR map)

- [ ] **Step 3.1: Write failing test for step detector**

Append to `tests/test_dog_state.py`:

```python
def _walk_trace(n_steps: int, fs: int = 20, step_period_s: float = 0.6):
    """Synthesize a 1D accel magnitude trace with N visible step peaks."""
    import math
    samples_per_step = int(fs * step_period_s)
    trace = []
    for i in range(n_steps * samples_per_step):
        phase = (i % samples_per_step) / samples_per_step
        # peak around phase 0.25, trough around 0.75
        a = 2.0 * math.sin(2 * math.pi * phase)
        trace.append(a)
    return trace


def test_step_detector_counts_steps():
    s = DogState()
    s.set_origin(alpha=0.0)
    trace = _walk_trace(n_steps=5)
    for a in trace:
        # IMU sample: alpha=0 (heading +x), accel magnitude variation in z
        s.ingest_imu(alpha=0.0, ax=0.0, ay=0.0, az=9.81 + a)
    # Each step ~0.6m along yaw=0 (+x)
    assert s.x > 5 * 0.55  # 5 steps * stride ~0.6 with ±10% tolerance
    assert s.x < 5 * 0.70
    assert abs(s.y) < 0.1   # straight line


def test_no_steps_no_movement():
    s = DogState()
    s.set_origin(alpha=0.0)
    # Constant gravity, no walking
    for _ in range(200):
        s.ingest_imu(alpha=0.0, ax=0.0, ay=0.0, az=9.81)
    assert s.x == 0.0
    assert s.y == 0.0


def test_yaw_follows_compass():
    s = DogState()
    s.set_origin(alpha=0.0)
    s.ingest_imu(alpha=90.0, ax=0.0, ay=0.0, az=9.81)
    # After one sample, smoothing only partially converged; check sign + direction
    assert s.yaw > 0
    # Pump many samples; should converge
    for _ in range(50):
        s.ingest_imu(alpha=90.0, ax=0.0, ay=0.0, az=9.81)
    import math
    assert abs(s.yaw - math.radians(90)) < 0.05
```

- [ ] **Step 3.2: Run, see fail**

```bash
pytest tests/test_dog_state.py -v
```

Expected: 3 fails — `AttributeError: 'DogState' object has no attribute 'ingest_imu'`.

- [ ] **Step 3.3: Implement `ingest_imu` with step detector**

Replace the contents of `backend/dog_state.py` with:

```python
from __future__ import annotations

import math
import os
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Optional


STEP_M = float(os.environ.get("DOG_STEP_M", "0.6"))
YAW_SMOOTH = 0.3            # 0..1; higher = faster snap to target
STEP_REFRACTORY_S = 0.35    # min seconds between detected steps
STEP_HI = 1.2               # rising threshold on detrended |a|-g
STEP_LO = -1.2              # falling threshold
ACCEL_WIN = 20              # samples for running mean (~1s at 20Hz)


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

    # Internal — step detector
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

    def ingest_imu(self, alpha: float, ax: float, ay: float, az: float) -> None:
        """One IMU sample from the phone. Updates pose using pedometer math."""
        self.touch()

        # 1. Yaw from compass (with smoothing)
        if self.alpha0 is None:
            self.alpha0 = alpha
        yaw_target = _wrap_to_pi(math.radians(alpha - self.alpha0))
        self.yaw = _wrap_to_pi(self.yaw + YAW_SMOOTH * _wrap_to_pi(yaw_target - self.yaw))

        # 2. Step detection on detrended accel magnitude
        mag = math.sqrt(ax * ax + ay * ay + az * az) - 9.81
        self._accel_buf.append(mag)
        if len(self._accel_buf) < self._accel_buf.maxlen:
            return  # warming up
        mean = sum(self._accel_buf) / len(self._accel_buf)
        detr = mag - mean

        now = time.monotonic()
        cooled = (now - self._last_step_at) > STEP_REFRACTORY_S
        if self._above_hi:
            if detr < STEP_LO:
                # falling-edge confirmation → one step
                self._above_hi = False
                if cooled:
                    self._last_step_at = now
                    self.x += STEP_M * math.cos(self.yaw)
                    self.y += STEP_M * math.sin(self.yaw)
        else:
            if detr > STEP_HI:
                self._above_hi = True


state = DogState()
```

- [ ] **Step 3.4: Run, all 7 pass**

```bash
pytest tests/test_dog_state.py -v
```

Expected: 7 passed.

- [ ] **Step 3.5: Use `ingest_imu` in the WS handler**

In `backend/main.py`, find the `dog_imu_ws` function added in Task 1 and replace its body with:

```python
@app.websocket("/ws/dog/imu")
async def dog_imu_ws(ws: WebSocket):
    """Phone-side dog.html streams DeviceMotion + DeviceOrientation samples here."""
    await ws.accept()
    try:
        while True:
            msg = await ws.receive_json()
            kind = msg.get("type")
            if kind == "origin":
                _dog_state.set_origin(float(msg["alpha"]))
            elif kind == "imu":
                alpha = msg.get("alpha")
                if alpha is None:
                    continue
                _dog_state.ingest_imu(
                    alpha=float(alpha),
                    ax=float(msg.get("ax", 0.0)),
                    ay=float(msg.get("ay", 0.0)),
                    az=float(msg.get("az", 9.81)),
                )
                await _broadcast({
                    "type": "dog_state",
                    "x": _dog_state.x,
                    "y": _dog_state.y,
                    "yaw": _dog_state.yaw,
                    "battery": _dog_state.battery,
                    "stale": _dog_state.stale,
                })
    except WebSocketDisconnect:
        pass
```

- [ ] **Step 3.6: Render the dog dot on `frontend/index.html` (signage view)**

Find the existing PiP `<script>` block added in Task 2 in `frontend/index.html` and append a new `<script>` block right after it (do NOT replace — keep the camera poller). Like the PiP, this dot is signage-only:

```html
<script>
(function dogDotOverlay(){
  if (!document.body.classList.contains('view-signage')) return;
  // Render a small marker for Laika's simulated position over the LiDAR map.
  // The LiDAR map already exists in this page; we overlay a fixed-position
  // dot scaled into the map's bounding box.
  const mapEl = document.querySelector('[data-lidar-map]') ||
                document.querySelector('.lidar-map') ||
                document.querySelector('canvas[data-map]') ||
                document.body;

  const dot = document.createElement('div');
  dot.id = 'dogDot';
  dot.style.cssText = `
    position: fixed; width: 14px; height: 14px; border-radius: 50%;
    background: #fa9740; box-shadow: 0 0 12px rgba(250,151,64,0.8);
    transform: translate(-50%, -50%); pointer-events: none; z-index: 999;
    transition: left 120ms linear, top 120ms linear, opacity 200ms linear;
    opacity: 0;
  `;
  document.body.appendChild(dot);

  // Until a real map calibration exists, place the dot inside the PiP frame as a
  // visible indicator that pose updates are flowing. A future calibration step
  // can replace this with a coordinate transform onto the LiDAR map.
  const pip = document.getElementById('dogPip');

  function place(x, y) {
    const box = (pip ? pip.getBoundingClientRect()
                      : { left: 24, top: 24, width: 200, height: 150 });
    // Map x,y meters → fraction of PiP (clamped). 1m == 12px-ish.
    const px = box.left + box.width  * 0.5 + Math.max(-1, Math.min(1, x / 8)) * (box.width  * 0.45);
    const py = box.top  + box.height * 0.5 - Math.max(-1, Math.min(1, y / 8)) * (box.height * 0.45);
    dot.style.left = px + 'px';
    dot.style.top  = py + 'px';
    dot.style.opacity = '1';
  }

  // Subscribe to the existing display WebSocket.
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  const ws = new WebSocket(`${proto}://${location.host}/ws/display`);
  ws.onmessage = (e) => {
    try {
      const m = JSON.parse(e.data);
      if (m.type === 'dog_state') {
        if (m.stale) { dot.style.opacity = '0.25'; }
        place(m.x || 0, m.y || 0);
      }
    } catch {}
  };
})();
</script>
```

- [ ] **Step 3.7: Run tests**

```bash
pytest -q
```

Expected: all green.

- [ ] **Step 3.8: Commit**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && \
git add backend/dog_state.py tests/test_dog_state.py backend/main.py frontend/index.html (?view=signage) && \
git commit -m "feat(dog): pedometer step detector + dog_state broadcast + display dot"
```

---

## Task 4 — Goal banner WS + `Go2Client` persistent connection

**Files:**
- Modify: `backend/go2_client.py` (add `Go2Client` class; preserve `send_navigation_goal`)
- Create: `tests/test_go2_client.py`
- Modify: `backend/main.py` (broadcast `/ws/dog/goal`, init `Go2Client` in lifespan)
- Modify: `frontend/dog.html` (already subscribes to `/ws/dog/goal` from Task 1 — verify)

- [ ] **Step 4.1: Write failing test for `Go2Client` queueing**

Create `tests/test_go2_client.py`:

```python
import asyncio
import pytest

from backend.directory import MatchResult
from backend.go2_client import Go2Client, send_navigation_goal


@pytest.fixture
def room():
    return MatchResult(
        id="4f-makerspace", name="Robotics Club & Makerspace", floor=4,
        x=12.0, y=3.5, yaw=0.5,
        description="Robotics lab", type="room",
    )


async def test_client_in_stub_mode_records_goal(room, monkeypatch):
    monkeypatch.setenv("GO2_WS_URL", "stub")
    c = Go2Client.from_env()
    ok = await c.send_goal(room)
    assert ok is True
    assert c.last_goal is not None
    assert c.last_goal.x == 12.0


async def test_backcompat_function_still_works(room, monkeypatch):
    monkeypatch.setenv("GO2_WS_URL", "stub")
    assert await send_navigation_goal(room) is True


async def test_unset_url_defaults_to_localhost_sim(monkeypatch):
    monkeypatch.delenv("GO2_WS_URL", raising=False)
    c = Go2Client.from_env()
    assert c.ws_url == "ws://localhost:8765"
```

- [ ] **Step 4.2: Run, see fail**

```bash
pytest tests/test_go2_client.py -v
```

Expected: `ImportError: cannot import name 'Go2Client' from 'backend.go2_client'`.

- [ ] **Step 4.3: Refactor `backend/go2_client.py`**

Replace the entire contents of `backend/go2_client.py` with:

```python
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import struct
from dataclasses import dataclass
from typing import Optional

from backend.directory import MatchResult

logger = logging.getLogger(__name__)


@dataclass
class _Goal:
    x: float
    y: float
    yaw: float


class Go2Client:
    """Persistent Foxglove WebSocket client.

    - `ws_url == "stub"`: log only, never connect.
    - Anything else: lazy connect, reconnect on failure, queue goals (drop-oldest).
    """

    def __init__(self, ws_url: str):
        self.ws_url = ws_url
        self.last_goal: Optional[_Goal] = None
        self._queue: asyncio.Queue[_Goal] = asyncio.Queue(maxsize=4)
        self._worker: Optional[asyncio.Task] = None
        self._connected = False

    @classmethod
    def from_env(cls) -> "Go2Client":
        url = os.environ.get("GO2_WS_URL", "ws://localhost:8765")
        return cls(url)

    async def send_goal(self, room: MatchResult) -> bool:
        g = _Goal(x=room.x, y=room.y, yaw=room.yaw)
        self.last_goal = g
        logger.info(
            "Go2 goal: %s  x=%.2f y=%.2f yaw=%.2f (floor %d)",
            room.name, room.x, room.y, room.yaw, room.floor,
        )

        if self.ws_url == "stub":
            return True

        try:
            self._queue.put_nowait(g)
        except asyncio.QueueFull:
            try:
                self._queue.get_nowait()  # drop oldest
            except asyncio.QueueEmpty:
                pass
            self._queue.put_nowait(g)

        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._run())
        return True

    async def _run(self) -> None:
        while True:
            g = await self._queue.get()
            try:
                await self._publish(g)
                self._connected = True
            except Exception as e:
                self._connected = False
                logger.warning("Go2 publish failed: %s (will retry on next goal)", e)
                # Drain the queue on failure; we always want only the latest goal.
                while not self._queue.empty():
                    g = self._queue.get_nowait()
                await asyncio.sleep(1.0)

    async def _publish(self, g: _Goal) -> None:
        import websocket  # websocket-client (sync, but cheap and already a dep)

        qz = math.sin(g.yaw / 2)
        qw = math.cos(g.yaw / 2)
        cdr = _encode_pose_stamped(g.x, g.y, 0.0, 0.0, 0.0, qz, qw)

        ws = websocket.WebSocket()
        ws.connect(
            self.ws_url,
            subprotocols=["foxglove.websocket.v1", "foxglove.sdk.v1"],
        )
        channel_id = 1
        ws.send(json.dumps({
            "op": "advertise",
            "channels": [{
                "id": channel_id,
                "topic": "/goal_pose",
                "encoding": "cdr",
                "schemaName": "geometry_msgs/msg/PoseStamped",
            }],
        }))
        await asyncio.sleep(0.05)
        header = struct.pack("<BIQ", 0x01, channel_id, 0)
        ws.send_binary(header + cdr)
        await asyncio.sleep(0.02)
        ws.close()


def _encode_pose_stamped(x, y, z, qx, qy, qz, qw) -> bytes:
    # CDR encapsulation + std_msgs/Header(seq, stamp.sec, stamp.nsec, frame_id) + Pose
    frame_id = b"map\x00"
    header = struct.pack("<III", 0, 0, 0) + struct.pack("<I", len(frame_id)) + frame_id
    pose = struct.pack("<7d", x, y, z, qx, qy, qz, qw)
    return b"\x00\x01\x00\x00" + header + pose


# ── Backward compat ───────────────────────────────────────────────────────────
# Kept so the existing test in tests/test_go2.py and the existing BackgroundTask
# call in backend/main.py continue to work. Prefer the Go2Client class for new code.

_default_client: Optional[Go2Client] = None


async def send_navigation_goal(room: MatchResult) -> bool:
    global _default_client
    if _default_client is None:
        _default_client = Go2Client.from_env()
    return await _default_client.send_goal(room)
```

- [ ] **Step 4.4: Run new and pre-existing Go2 tests**

```bash
pytest tests/test_go2_client.py tests/test_go2.py -v
```

Expected: all pass. The pre-existing tests in `tests/test_go2.py` may have set `monkeypatch.delenv("GO2_WS_URL", ...)` expecting stub behavior. **Important:** the new default is `ws://localhost:8765`, not stub — so pre-existing tests will try a real WS connection. Check whether `tests/test_go2.py::test_stub_mode_returns_true` still passes.

- [ ] **Step 4.5: Patch pre-existing test to use the new explicit stub**

If the previous step shows the pre-existing tests failing because they unset `GO2_WS_URL` (which now means "use sim" not "stub"), update them.

Edit `tests/test_go2.py` — replace both `monkeypatch.delenv("GO2_WS_URL", raising=False)` lines with:

```python
    monkeypatch.setenv("GO2_WS_URL", "stub")
```

Also reset the cached client between tests. At the top of `tests/test_go2.py`, after the imports, add:

```python
@pytest.fixture(autouse=True)
def _reset_default_client():
    import backend.go2_client as g
    g._default_client = None
    yield
    g._default_client = None
```

- [ ] **Step 4.6: Run tests, all pass**

```bash
pytest tests/test_go2.py tests/test_go2_client.py -v
```

Expected: all pass.

- [ ] **Step 4.7: Wire `/ws/dog/goal` broadcast on every matched destination**

In `backend/main.py`, near the existing `_ws_clients: list[WebSocket] = []` line, add:

```python
_dog_goal_clients: list[WebSocket] = []
```

After `_broadcast` is defined, add:

```python
async def _broadcast_dog_goal(payload: dict) -> None:
    dead: list[WebSocket] = []
    for ws in list(_dog_goal_clients):
        try:
            await ws.send_text(json.dumps(payload))
        except Exception:
            dead.append(ws)
    for ws in dead:
        if ws in _dog_goal_clients:
            _dog_goal_clients.remove(ws)


@app.websocket("/ws/dog/goal")
async def dog_goal_ws(ws: WebSocket):
    await ws.accept()
    _dog_goal_clients.append(ws)
    try:
        while True:
            await ws.receive_text()  # keepalive
    except WebSocketDisconnect:
        pass
    finally:
        if ws in _dog_goal_clients:
            _dog_goal_clients.remove(ws)
```

Inside `webhook_navigate`, after the existing `await _broadcast(...)` line, add:

```python
    await _broadcast_dog_goal({
        "type": "goal",
        "name": match.name,
        "floor": match.floor,
        "x":     match.x,
        "y":     match.y,
        "yaw":   match.yaw,
    })
```

- [ ] **Step 4.8: Run full suite green**

```bash
pytest -q
```

Expected: all green.

- [ ] **Step 4.9: Commit**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && \
git add backend/go2_client.py tests/test_go2.py tests/test_go2_client.py backend/main.py && \
git commit -m "feat(go2): Go2Client persistent connection + goal-banner WS for dog.html"
```

---

## Task 5 — README "Demo modes" + cleanup + tag P2

**Files:**
- Modify: `README.md`

- [ ] **Step 5.1: Add "Demo modes" section to `README.md`**

Find the existing `## Go2 Integration` section in `README.md`. Replace that section and everything below "## Latency" with:

```markdown
## Demo modes

Laika has three modes, selected by env vars:

| Mode  | `GO2_WS_URL`              | `DOG_CAMERA_ENABLED` | `FOXGLOVE_SIM` | Camera source              | Use                       |
|-------|---------------------------|----------------------|----------------|----------------------------|---------------------------|
| stub  | `stub`                    | `0`                  | `0`            | none                       | offline dev / CI          |
| phone | `ws://localhost:8765` *   | `1` (default)        | `1` (Task 6+)  | Iriun virtual webcam       | hackathon demo / today    |
| go2   | `ws://<robot-ip>:8765`    | `0`                  | `0`            | `http://<robot-ip>:8080/latest.jpg` | HOIV deployment  |

\* Default when `GO2_WS_URL` is unset.

### Phone-as-dog setup (today)

1. Install **Iriun Webcam** on the Android phone, run it; install the Iriun macOS client and confirm the phone shows up as a virtual webcam.
2. `IRIUN_DEVICE_INDEX` defaults to `0`; bump it (e.g. `IRIUN_DEVICE_INDEX=1`) if the wrong webcam shows up.
3. Open `http://<laptop-ip>:8000/static/dog.html` on the phone in Chrome.
4. Tap **Grant sensors**, then tap **Set origin** while facing the building's front entrance — that becomes map +x.
5. Open the signage screen at `http://<laptop-ip>:8000/static/index.html?view=signage` on a second laptop. You'll see the phone's camera as a PiP and a moving orange dot as the phone walks.

### Real-robot setup (post-hack)

Set `GO2_WS_URL=ws://<robot-ip>:8765` and `FOXGLOVE_SIM=0`. Restart the backend — no other code changes.

## Go2 Integration

Foxglove WebSocket Protocol v1, `geometry_msgs/PoseStamped` published on `/goal_pose` with `frame_id="map"`. Compatible with the official Go2 bridge described in the integration guide. See `backend/go2_client.py::Go2Client`.
```

- [ ] **Step 5.2: Sanity-check the README renders**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && head -120 README.md
```

Expected: clean Markdown, no broken sections.

- [ ] **Step 5.3: Run the full test suite one more time**

```bash
pytest -q
```

Expected: all green.

- [ ] **Step 5.4: Commit + tag**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && \
git add README.md && \
git commit -m "docs(readme): Demo modes — stub / phone / go2" && \
git tag phone-stand-in-works
```

**🚧 P2 cut line. If 13:00 has hit or anything in Tasks 1–5 was rough, ship here.**

---

## Task 6 — `foxglove_sim.py` skeleton (handshake)

**Files:**
- Create: `backend/foxglove_sim.py`
- Create: `tests/test_foxglove_sim.py`
- Modify: `backend/main.py` (start sim in lifespan when `FOXGLOVE_SIM=1`)

- [ ] **Step 6.1: Write failing test for connection + advertise frame**

Create `tests/test_foxglove_sim.py`:

```python
import asyncio
import json
import pytest
import websockets

from backend.foxglove_sim import FoxgloveSim


async def test_sim_sends_advertise_on_connect():
    sim = FoxgloveSim(host="127.0.0.1", port=18765)
    await sim.start()
    try:
        async with websockets.connect(
            "ws://127.0.0.1:18765",
            subprotocols=["foxglove.websocket.v1"],
        ) as ws:
            # Expect serverInfo then advertise within ~1s
            advertise = None
            for _ in range(5):
                msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                if isinstance(msg, str):
                    m = json.loads(msg)
                    if m.get("op") == "advertise":
                        advertise = m
                        break
            assert advertise is not None
            topics = {c["topic"] for c in advertise["channels"]}
            assert "/odom" in topics
            assert "/battery" in topics
    finally:
        await sim.stop()
```

- [ ] **Step 6.2: Run, see fail**

```bash
pytest tests/test_foxglove_sim.py -v
```

Expected: `ModuleNotFoundError: No module named 'backend.foxglove_sim'`.

- [ ] **Step 6.3: Implement minimal `backend/foxglove_sim.py`**

```python
from __future__ import annotations

import asyncio
import json
import logging
import struct
from typing import Optional

import websockets

logger = logging.getLogger(__name__)


CHANNELS = [
    {"id": 1, "topic": "/odom",
     "encoding": "cdr", "schemaName": "nav_msgs/msg/Odometry", "schema": ""},
    {"id": 2, "topic": "/battery",
     "encoding": "cdr", "schemaName": "sensor_msgs/msg/BatteryState", "schema": ""},
]


class FoxgloveSim:
    """Minimal Foxglove WebSocket Protocol v1 server.

    Speaks just enough of the protocol for `backend.go2_client.Go2Client`
    to connect identically to the real Go2 bridge.
    """

    def __init__(self, host: str = "0.0.0.0", port: int = 8765):
        self.host = host
        self.port = port
        self._server: Optional[websockets.WebSocketServer] = None

    async def start(self) -> None:
        self._server = await websockets.serve(
            self._handler,
            self.host,
            self.port,
            subprotocols=["foxglove.websocket.v1", "foxglove.sdk.v1"],
        )
        logger.info("foxglove_sim listening on ws://%s:%d", self.host, self.port)

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def _handler(self, ws) -> None:
        try:
            await ws.send(json.dumps({
                "op": "serverInfo",
                "name": "laika-foxglove-sim",
                "capabilities": ["clientPublish"],
                "supportedEncodings": ["cdr"],
            }))
            await ws.send(json.dumps({"op": "advertise", "channels": CHANNELS}))

            subs: set[int] = set()
            client_channels: dict[int, dict] = {}

            async for raw in ws:
                if isinstance(raw, str):
                    msg = json.loads(raw)
                    op = msg.get("op")
                    if op == "subscribe":
                        for s in msg.get("subscriptions", []):
                            subs.add(int(s["channelId"]))
                    elif op == "clientAdvertise":
                        for ch in msg.get("channels", []):
                            client_channels[int(ch["id"])] = ch
                elif isinstance(raw, (bytes, bytearray)):
                    # Inbound publish — decode in Task 7.
                    pass
        except websockets.ConnectionClosed:
            pass
```

- [ ] **Step 6.4: Run, test passes**

```bash
pytest tests/test_foxglove_sim.py -v
```

Expected: 1 passed.

- [ ] **Step 6.5: Start sim from `lifespan` when `FOXGLOVE_SIM=1`**

In `backend/main.py`, near the top:

```python
from backend.foxglove_sim import FoxgloveSim
```

Inside the `lifespan` function (after the `_dog_camera.start()` block), add:

```python
    global _foxglove_sim
    if os.environ.get("FOXGLOVE_SIM", "0") == "1":
        try:
            _foxglove_sim = FoxgloveSim(
                host=os.environ.get("FOXGLOVE_SIM_HOST", "0.0.0.0"),
                port=int(os.environ.get("FOXGLOVE_SIM_PORT", "8765")),
            )
            await _foxglove_sim.start()
        except Exception as e:
            logger.warning("foxglove_sim failed to start: %s", e)
            _foxglove_sim = None
```

And after the existing `_dog_camera.stop()` line in the same function:

```python
    if _foxglove_sim is not None:
        await _foxglove_sim.stop()
```

Add the module-level singleton near `_dog_camera`:

```python
_foxglove_sim: Optional[FoxgloveSim] = None
```

- [ ] **Step 6.6: Run full suite**

```bash
pytest -q
```

Expected: all green.

- [ ] **Step 6.7: Commit**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && \
git add backend/foxglove_sim.py tests/test_foxglove_sim.py backend/main.py && \
git commit -m "feat(go2): foxglove sim handshake (serverInfo + advertise)"
```

---

## Task 7 — CDR encoders + outbound `/odom`,`/battery` republish + inbound `/goal_pose` decode

**Files:**
- Modify: `backend/foxglove_sim.py` (add encoders + publish loop + goal decoder)
- Modify: `tests/test_foxglove_sim.py` (round-trip test against `_encode_pose_stamped`)

- [ ] **Step 7.1: Write failing round-trip test**

Append to `tests/test_foxglove_sim.py`:

```python
def test_encode_and_decode_pose_stamped_roundtrip():
    from backend.go2_client import _encode_pose_stamped
    from backend.foxglove_sim import decode_pose_stamped
    import math

    qz = math.sin(0.7 / 2)
    qw = math.cos(0.7 / 2)
    cdr = _encode_pose_stamped(1.5, -2.25, 0.0, 0.0, 0.0, qz, qw)
    out = decode_pose_stamped(cdr)
    assert abs(out["x"] - 1.5) < 1e-9
    assert abs(out["y"] - -2.25) < 1e-9
    assert abs(out["yaw"] - 0.7) < 1e-3


async def test_sim_receives_goal_pose():
    import asyncio, struct, math, websockets
    from backend.go2_client import _encode_pose_stamped
    from backend.foxglove_sim import FoxgloveSim
    from backend import dog_state

    sim = FoxgloveSim(host="127.0.0.1", port=18766)
    await sim.start()
    dog_state.state.current_goal = None
    try:
        async with websockets.connect(
            "ws://127.0.0.1:18766",
            subprotocols=["foxglove.websocket.v1"],
        ) as ws:
            # Drain serverInfo + advertise
            for _ in range(3):
                try:
                    await asyncio.wait_for(ws.recv(), timeout=0.3)
                except asyncio.TimeoutError:
                    break

            # Client-advertise /goal_pose
            await ws.send(json.dumps({
                "op": "clientAdvertise",
                "channels": [{
                    "id": 99, "topic": "/goal_pose",
                    "encoding": "cdr",
                    "schemaName": "geometry_msgs/msg/PoseStamped",
                }],
            }))

            qz, qw = math.sin(0.3), math.cos(0.3)
            cdr = _encode_pose_stamped(2.0, 3.0, 0.0, 0.0, 0.0, qz, qw)
            header = struct.pack("<BIQ", 0x01, 99, 0)
            await ws.send(header + cdr)
            await asyncio.sleep(0.15)

            assert dog_state.state.current_goal is not None
            assert abs(dog_state.state.current_goal.x - 2.0) < 1e-6
            assert abs(dog_state.state.current_goal.y - 3.0) < 1e-6
    finally:
        await sim.stop()
```

- [ ] **Step 7.2: Run, see fail**

```bash
pytest tests/test_foxglove_sim.py -v
```

Expected: `ImportError: cannot import name 'decode_pose_stamped'`.

- [ ] **Step 7.3: Add `decode_pose_stamped` + goal-frame handling to `backend/foxglove_sim.py`**

Add (above `class FoxgloveSim`):

```python
import math


def decode_pose_stamped(cdr: bytes) -> dict:
    """Reverse of go2_client._encode_pose_stamped.

    Layout: 4-byte CDR encapsulation header + std_msgs/Header (seq u32, sec u32,
    nsec u32, frame_id u32-length+bytes) + Pose (7 × float64).
    """
    p = 4  # skip encapsulation
    _seq, _sec, _nsec = struct.unpack_from("<III", cdr, p); p += 12
    fl = struct.unpack_from("<I", cdr, p)[0]; p += 4
    p += fl  # skip frame_id bytes (including NUL)
    # Align to 8 for the float64 sequence (CDR alignment rule). The encoder
    # produces frame_id b"map\x00" → 4 bytes, total so far = 4+12+4+4 = 24
    # which is already 8-aligned. Keep this assumption in sync with the encoder.
    if p % 8 != 0:
        p += 8 - (p % 8)
    x, y, z, qx, qy, qz, qw = struct.unpack_from("<7d", cdr, p)
    siny_cosp = 2.0 * (qw * qz + qx * qy)
    cosy_cosp = 1.0 - 2.0 * (qy * qy + qz * qz)
    yaw = math.atan2(siny_cosp, cosy_cosp)
    return {"x": x, "y": y, "yaw": yaw}
```

Then modify the binary branch of `_handler` to decode goal-pose frames and update `dog_state`:

```python
                elif isinstance(raw, (bytes, bytearray)):
                    if len(raw) < 13 or raw[0] != 0x01:
                        continue
                    channel_id = struct.unpack_from("<I", raw, 1)[0]
                    ch = client_channels.get(channel_id)
                    if not ch:
                        continue
                    if ch.get("topic") == "/goal_pose":
                        from backend import dog_state as _ds
                        pose = decode_pose_stamped(bytes(raw[13:]))
                        _ds.state.current_goal = _ds.Goal(
                            name="external",
                            floor=0,
                            x=pose["x"], y=pose["y"], yaw=pose["yaw"],
                        )
```

- [ ] **Step 7.4: Run tests, all green**

```bash
pytest tests/test_foxglove_sim.py -v
```

Expected: 3 passed.

- [ ] **Step 7.5: Commit**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && \
git add backend/foxglove_sim.py tests/test_foxglove_sim.py && \
git commit -m "feat(go2): sim decodes inbound goal_pose; CDR round-trip green"
```

---

## Task 8 — `Go2Client` → sim integration test (end-to-end loop)

**Files:**
- Create: `tests/test_go2_sim_e2e.py`

- [ ] **Step 8.1: Write end-to-end test**

Create `tests/test_go2_sim_e2e.py`:

```python
import asyncio
import pytest

from backend.directory import MatchResult
from backend.foxglove_sim import FoxgloveSim
from backend.go2_client import Go2Client
from backend import dog_state


async def test_go2client_publishes_to_sim_and_updates_dog_state(monkeypatch):
    sim = FoxgloveSim(host="127.0.0.1", port=18767)
    await sim.start()
    dog_state.state.current_goal = None
    try:
        room = MatchResult(
            id="2f-cafe", name="HOIV Cafe", floor=2,
            x=4.5, y=-1.25, yaw=1.0,
            description="Espresso bar", type="room",
        )
        client = Go2Client(ws_url="ws://127.0.0.1:18767")
        ok = await client.send_goal(room)
        assert ok is True

        # Let the worker run + sim receive
        for _ in range(50):
            await asyncio.sleep(0.1)
            if dog_state.state.current_goal is not None:
                break

        assert dog_state.state.current_goal is not None
        assert abs(dog_state.state.current_goal.x - 4.5) < 1e-3
        assert abs(dog_state.state.current_goal.y - -1.25) < 1e-3
    finally:
        await sim.stop()
```

- [ ] **Step 8.2: Run**

```bash
pytest tests/test_go2_sim_e2e.py -v
```

Expected: 1 passed. If CDR alignment drifts (e.g. yaw mismatch), revisit Task 7 Step 7.3 — the alignment comment is the most likely culprit; verify `p` is 8-aligned before reading the pose floats.

- [ ] **Step 8.3: Manual smoke: backend up, send a goal, confirm signage updates**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && \
FOXGLOVE_SIM=1 DOG_CAMERA_ENABLED=0 \
ELEVENLABS_API_KEY=x ELEVENLABS_AGENT_ID=x \
uvicorn backend.main:app --port 8000 &
sleep 2
curl -s -X POST http://localhost:8000/webhook/navigate \
  -H 'Content-Type: application/json' \
  -d '{"destination_query":"robotics"}' | python -m json.tool
kill %1 2>/dev/null
```

Expected: `"matched": true` in the response, `x/y/yaw` fields populated, server logs show `Go2 goal: Robotics ...` and `foxglove_sim listening on ws://0.0.0.0:8765`.

- [ ] **Step 8.4: Commit + tag P3**

```bash
cd "/Users/jeromtom/Documents/START HACK Vienna" && \
git add tests/test_go2_sim_e2e.py && \
git commit -m "test(go2): end-to-end Go2Client → foxglove_sim → dog_state.current_goal" && \
git tag p3-foxglove-sim-works
```

**P3 complete. Ready to merge `feature/go2-phone-stand-in` to `main`.**

---

## Deferred from spec (deliberate)

The spec describes outbound `/odom`, `/battery`, `/camera/compressed` republish from the Foxglove sim at 10 Hz / 1 Hz / 10 Hz. The plan implements only the inbound `/goal_pose` decode (Task 7), because:

- The Laika demo path doesn't read from the sim — the doorbell/signage UI reads `dog_state` directly via the existing display WS.
- The spec's load-bearing claim — *"`go2_client.py` speaks the same protocol against sim and real robot"* — is proven by the inbound surface (Task 8 e2e test). The outbound surface is only useful for opening Foxglove Studio against the sim, which isn't in the demo script.

If post-hack work needs Foxglove Studio observability against the sim, add a Task 7b that loops `dog_state` → CDR `Odometry` / `BatteryState` → binary `0x01` frame on subscribed channels. Encoders mirror the existing `_encode_pose_stamped` shape.

## Post-implementation checklist

After all tasks land:

- [ ] `pytest -q` is green.
- [ ] `git log --oneline` shows ≥6 commits since branch start, each ≤1 task.
- [ ] `README.md` "Demo modes" table is accurate.
- [ ] `frontend/dog.html` works in Chrome on Android: sensors flow, banner updates on goal, "Set origin" works.
- [ ] Signage page shows live camera PiP + moving dog dot in phone mode.
- [ ] With `GO2_WS_URL=stub` the existing legacy behavior is preserved (sanity for fallback).
- [ ] PR description references this plan and the spec.
