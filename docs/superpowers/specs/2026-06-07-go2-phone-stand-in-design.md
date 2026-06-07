# Go2 Phone-Stand-In — Pre-Freeze Hardening Spec

**Date:** 2026-06-07 (code-freeze day, 14:00 sharp)
**Author:** Laika team
**Scope target:** START Hack HOIV Robo Dog track — "Future Readiness (the extra mile)" criterion (15%)

## Goal

Get Laika's architecture meaningfully closer to running on a real Unitree Go2 *without* having the robot in the room today. Use an Android phone (camera via Iriun, sensors via a browser page) as a live stand-in for the Go2 so the demo shows an honest end-to-end loop, and so the same code path will work against the real robot at HOIV by swapping a single env var.

## Non-goals

- Real SLAM, position correction, or sensor fusion. Position is pedometer-quality, sufficient for a demo, dishonest as navigation.
- Phone-side autonomous navigation. The phone receives the goal as a banner ("Heading to X"), not as a Nav2 plan.
- LiDAR / point cloud handling. The existing 4F PNG map is the visualization surface.
- Re-routing the demo's primary path through the robot integration. The signage WebSocket loop (~<150 ms) stays the primary visitor-facing path; the Go2/phone surface runs alongside.

## Architecture

```
PHONE (Android)
    Iriun app  ──────────────► virtual webcam on laptop
    Chrome → dog.html
        DeviceOrientationEvent (compass)
        DeviceMotionEvent      (accel for step detection)
            │
            ▼ WS  /ws/dog/imu  (20 Hz)
LAPTOP (existing FastAPI / uvicorn process)
    dog_camera.py   OpenCV grabs Iriun frames at ~10 fps  →  GET /dog/latest.jpg
    dog_state.py    IMU samples → (x, y, yaw), battery; in-memory single source of truth
    foxglove_sim.py (P3)  WS server on :8765
        advertises /odom, /battery, /camera/compressed; accepts /goal_pose publishes
    go2_client.py   persistent WS client; publishes goals to GO2_WS_URL
                    default GO2_WS_URL = ws://localhost:8765 (sim)
    main.py         broadcasts goal + dog state on existing /ws/signage
        │
        ▼
DOORBELL UI  +  SIGNAGE UI
    show dog camera PiP (img polling /dog/latest.jpg)
    show dog position dot on 4F LiDAR map
    goal banner on dog.html ("Heading to Robotics Club")
```

The architectural invariant: **`go2_client.py` doesn't know whether `ws://...:8765` is the phone-stand-in or a real Go2**. The only switch between phone-mode and Go2-mode is the value of `GO2_WS_URL`.

## Components

### New files

#### `backend/dog_state.py` (~80 LoC)
- `DogState` dataclass: `x: float, y: float, yaw: float, vx: float, vy: float, battery: float, last_imu_at: float, current_goal: Optional[Goal], stale: bool`.
- `ingest_imu(orientation, motion)`: pedometer-style update (see Algorithms).
- `set_origin(alpha0)`: zero the heading offset and `(x, y)`.
- `mark_stale_if_silent(timeout=2s)`: background task; flips `stale=True` when phone disconnects.
- Async-safe via a single `asyncio.Lock`; reads are unlocked snapshots.
- Knows nothing about WebSockets, Foxglove, or camera.

#### `backend/dog_camera.py` (~60 LoC)
- Background thread, OpenCV `VideoCapture` on the Iriun device index (env: `IRIUN_DEVICE_INDEX`, default `0`).
- Grabs at ~10 fps, JPEG-encodes, caches latest bytes + timestamp under a `threading.Lock`.
- FastAPI route `GET /dog/latest.jpg` → returns cached bytes with `Cache-Control: no-store`. Matches the Go2's `http://robot.local:8080/latest.jpg` contract.
- `GET /dog/health` returns `{ "ok": bool, "last_frame_age_ms": int }`. Also matches Go2.

#### `backend/foxglove_sim.py` (~180 LoC) — P3 stretch only
- aiohttp or websockets-based WS server on `0.0.0.0:8765`.
- Accepts subprotocols `foxglove.websocket.v1` and `foxglove.sdk.v1`; selects `v1`.
- On connect: sends `serverInfo`, then one `advertise` JSON frame for `/odom` (`nav_msgs/msg/Odometry`), `/battery` (`sensor_msgs/msg/BatteryState`), `/camera/compressed` (`sensor_msgs/msg/CompressedImage`).
- Handles `subscribe` JSON: starts pushing CDR binary frames at per-topic cadence (`/odom` 10 Hz, `/battery` 1 Hz, `/camera/compressed` 10 Hz from `dog_camera`).
- Handles `clientAdvertise` for `/goal_pose` and inbound binary `0x01` frames: CDR-decode `geometry_msgs/PoseStamped`, update `dog_state.current_goal`.
- Hand-rolled CDR encoders for the three outbound message types, mirroring the existing `_encode_pose_stamped` in `go2_client.py`. No `rclpy` dep.
- Disabled by env: `FOXGLOVE_SIM=1` to enable. Off by default in case dependencies break.

#### `frontend/dog.html` (~120 LoC, served via existing `/static/` mount on `frontend/`)
- Two buttons: **[Grant sensors]** (calls `DeviceMotionEvent.requestPermission` / `DeviceOrientationEvent.requestPermission` — both are no-ops on Android but kept for future iOS), **[Set origin]** (captures current `alpha`, sends to backend, zeros position).
- Opens WS to `/ws/dog/imu`, sends `{alpha, beta, gamma, ax, ay, az, t}` at 20 Hz.
- Subscribes to `/ws/dog/goal` and shows a big centered banner with the current goal and floor.
- Shows current battery, sample rate, connection state in a small status footer (debug aid for the demo).

### Touched files

#### `backend/main.py`
- Add routes: `GET /dog/latest.jpg`, `GET /dog/health`, `WS /ws/dog/imu`, `WS /ws/dog/goal`. (`dog.html` is reached via the existing `/static/` mount.)
- Startup: launch `dog_camera` thread; if `FOXGLOVE_SIM=1`, launch `foxglove_sim` task; create singleton `Go2Client` and hold in `app.state`.
- Wire `DogState` into the existing signage broadcast: every state change pushes `{type: "dog_state", x, y, yaw, battery, stale}` on `/ws/signage`.
- Extend the existing goal-emit path: when a destination is matched, also push `{type: "goal", name, floor, x, y, yaw}` on `/ws/dog/goal`.

#### `backend/go2_client.py`
- Default `GO2_WS_URL` to `ws://localhost:8765` when unset (was: pure log-stub). Stub mode is preserved with `GO2_WS_URL=stub` (explicit).
- Convert to a `Go2Client` class with a persistent connection: lazy connect on first goal, reconnect with 1s backoff on failure, goals queued through an `asyncio.Queue` (max 4, drop-oldest on overflow).
- Preserve the existing `_encode_pose_stamped` helper unchanged.

#### `frontend/display.html` (existing signage screen)
- Add a small camera PiP `<img>` polling `/dog/latest.jpg` every 100 ms.
- Read `dog_state` from the existing signage WS stream and render a small marker on the LiDAR map canvas. Greyed out when `stale: true`.

#### `README.md`
- New "Demo modes" section documenting: `stub` (no robot), `phone` (default — Iriun + dog.html), `go2` (real robot via `GO2_WS_URL=ws://<ip>:8765`).
- New "Go2 Integration" subsection noting protocol compliance with the integration guide (Foxglove WebSocket Protocol v1, `geometry_msgs/PoseStamped` on `/goal_pose`, HTTP camera at `/latest.jpg`).

## Algorithms

### IMU → pose (pedometer style)

Inputs per WS frame from phone:
- `alpha` ∈ [0, 360) — compass heading (`DeviceOrientationEvent.alpha`).
- `ax, ay, az` — `DeviceMotionEvent.accelerationIncludingGravity`, m/s².
- `t` — phone-side timestamp (ms).

Backend state per `DogState`:
- `alpha0` — captured at "Set origin", default `None` → first sample sets it.
- `(x, y, yaw)` in metres / radians on the map frame.
- `step_buf` — last ~1s of accel magnitudes for the step detector.

Update rule:
1. `yaw_target = wrap_to_pi(deg2rad(alpha - alpha0))`; smooth: `yaw += 0.3 * wrap_to_pi(yaw_target - yaw)` (τ ≈ 0.15s at 20 Hz).
2. `mag = sqrt(ax² + ay² + az²) - 9.81`; bandpass: subtract running mean over last 1s.
3. Step detection: rising threshold crossing of `mag` above `+1.2` followed by falling crossing below `-1.2`, with a refractory period of 350 ms. Each detected step:
   - `x += STEP_M * cos(yaw)`; `y += STEP_M * sin(yaw)`.
   - `STEP_M = 0.6` (typical adult stride; tuneable env var).
4. Battery: if phone sends `battery_pct` (via `navigator.getBattery()` when available), use it; else `100 - 0.5 * minutes_since_start`, clamped to `[20, 100]`.

This is pedometer-grade dead reckoning. It looks correct to a watcher (dot moves when judge walks, stops when they stop, turns when they turn). It is not navigation.

### Goal routing

`backend/main.py`'s existing destination-matched handler:

```
on destination matched (room: MatchResult):
    broadcast_signage({type: "destination", room})       # existing
    broadcast_dog_goal({type: "goal", room})             # new — phone banner
    asyncio.create_task(app.state.go2.send_goal(room))   # uses persistent Go2Client
```

`Go2Client.send_goal(room)`:
- Push `(x, y, yaw)` onto the internal queue.
- Worker task drains the queue, publishes CDR `PoseStamped` on `/goal_pose` via the persistent WS.
- On WS failure, log + mark unhealthy, reconnect in 1s. Queue overflow drops oldest.

The signage loop is untouched — robot/sim failures never affect visitor-facing latency.

## Protocol notes (Foxglove sim)

These are the subtle points from the Go2 Integration Guide that the sim must respect to keep `go2_client.py` unchanged between sim and real robot:

- Offer **both** subprotocols `foxglove.websocket.v1` and `foxglove.sdk.v1` on the server `Sec-WebSocket-Protocol` response; pick `v1`.
- Outbound message frames use 1-byte op (`0x01`) + 4-byte channel id LE + 8-byte nanosecond timestamp LE + CDR payload. Total 13-byte header (matches the guide's "skip 13-byte header" note for decoders).
- CDR payload begins with 4-byte encapsulation header `00 01 00 00` (CDR little-endian, options=0).
- All channels declared in a single `advertise` JSON frame after `serverInfo`. Cadenced republish loops only start after the matching `subscribe` arrives.
- Inbound `/goal_pose` is decoded by stripping the same 13-byte header and parsing the CDR PoseStamped exactly as `go2_client._encode_pose_stamped` produces it. A round-trip unit test asserts decode(encode(x,y,yaw)) == (x,y,yaw) before we ship the sim.

## Demo modes (env-driven)

| Mode | `GO2_WS_URL` | `FOXGLOVE_SIM` | Camera source | Use |
|---|---|---|---|---|
| `stub` (legacy) | `stub` | `0` | none | offline dev |
| `phone` (default) | `ws://localhost:8765` | `1` | Iriun virtual webcam | hackathon demo |
| `go2` | `ws://<robot-ip>:8765` | `0` | `http://<robot-ip>:8080/latest.jpg` | HOIV deployment |

## Testing

- `test_dog_state.py`: step detector hits exactly N times for synthetic walk traces; yaw smoothing converges; stale flag flips after silent timeout.
- `test_foxglove_sim_cdr_roundtrip.py`: `go2_client._encode_pose_stamped(x,y,yaw)` → sim decode → exact match. Asserts the protocol-level invariant.
- `test_go2_client_persistent.py`: client reconnects on WS drop; queue drops oldest on overflow; goals sent during reconnect aren't lost.
- Existing tests must still pass.

## Build slices and cut lines

| # | Slice | Time | Mergeable here? |
|---|---|---|---|
| 1 | `dog_state.py` + `/ws/dog/imu` + `dog.html` skeleton | 45 min | yes (no UI integration) |
| 2 | `dog_camera.py` + signage PiP | 30 min | yes |
| 3 | Step detector + LiDAR dot on signage | 45 min | yes |
| 4 | Goal banner WS + `Go2Client` persistent connection | 30 min | **P2 demo complete** |
| 5 | README "Demo modes" + cleanup + tests green | 20 min | **ship-able** |
| 6 | `foxglove_sim.py` handshake (advertise/subscribe) | 30 min | partial |
| 7 | CDR encoders for `Odometry` + `BatteryState` + round-trip test | 45 min | yes |
| 8 | Repoint `go2_client` at `ws://localhost:8765`; integration test | 20 min | **P3 demo complete** |

**Cut lines:**
- By 13:00 local, complete through slice 5 or revert to stub mode. Don't ship a half-built `dog_state`.
- By 13:30, decide P3 go/no-go. P3 is opt-in via `FOXGLOVE_SIM=1`; if it's flaky we ship with the flag off and the README documents it as an opt-in mode.
- No code changes after 13:45 except README polish.

## Risks

- **CDR padding bugs in `foxglove_sim`.** Mitigation: round-trip test in slice 7 must pass before slice 8 reroutes `go2_client`.
- **Iriun device index varies** between machines/restarts. Mitigation: `IRIUN_DEVICE_INDEX` env var with auto-fallback that scans indices 0–3 and picks one that returns non-black frames.
- **Android DeviceMotion / DeviceOrientation throttling on locked screen.** Mitigation: keep `dog.html` foregrounded; WakeLock API request on page open.
- **Compass drift indoors near metal.** Acceptable — judge sees direction relative, not absolute. Document it.
- **Demo on stage Wi-Fi is unreliable.** Mitigation: laptop hotspot for the phone; tested before pitch.

## Pitch line (for the 3-min video)

> "We didn't have the dog today, so we made the phone be the dog. Iriun streams the camera through the same HTTP endpoint the Go2 exposes. The phone's compass and accelerometer stream over WebSocket, and our in-process Foxglove server republishes them as `/odom`. Our navigation client connects to `localhost:8765` today, and `go2.local:8765` on Wednesday at HOIV. Same code, same protocol, one env var changes."

## Out of scope (explicitly)

- Real SLAM or sensor fusion.
- Phone receiving Nav2 plans.
- LiDAR / point cloud handling.
- Door unlock, dog motion control, voice synthesis on the dog itself.
- Multi-floor pathfinding (the prebuilt 4F map is the only navigable surface; other floors are display-only).
