# Laika — HOIV Vienna Voice Concierge

> **START Hack Vienna '26 · HOIV Robo Dog track**  
> github.com/jeromtom/laika

AI-powered voice concierge for HOIV Vienna. A visitor rings the bell, speaks to Laika, and the 4K signage screen updates in under 150 ms — no receptionist needed.

Laika is named after the first dog in space. She greets every visitor with a warm Russian accent, understands in natural language where they want to go, and guides them — the software brain that will eventually run on a Unitree Go2 robot dog at HOIV.

## Architecture

```
Visitor speaks
     │
     ▼
ElevenLabs Conversational AI (Laika agent)
     │  tool calls (navigate_to, register_guest, check_person, show_event)
     ▼
FastAPI backend  ──► fuzzy match (hoiv_directory.json)
     │               ──► in-memory guest registry
     │
     ▼  WebSocket broadcast (<150 ms)
Signage screen (teammate's laptop, kiosk mode)
     │
     ▼  background task
Go2 Foxglove WS navigation goal
```

## Two-screen setup

| Screen | URL | Purpose |
|---|---|---|
| Doorbell (your laptop) | `http://localhost:8000/static/index.html?view=doorbell` | Microphone + ElevenLabs voice UI |
| Signage (teammate's laptop) | `http://<your-ip>:8000/static/index.html?view=signage` | 4K destination display |

## Quick Start

### 1. Clone & install
```bash
git clone https://github.com/jeromtom/laika.git
cd laika
pip install -r requirements.txt
```

### 2. Configure
```bash
cp .env.example .env
# Required: ELEVENLABS_API_KEY, ELEVENLABS_AGENT_ID
# Optional: GO2_WS_URL (ws://<robot-ip>:8765)
```

### 3. Set up Cloudflare Tunnel (one-time)
```bash
brew install cloudflared
cloudflared login                                        # browser opens → authorize jeromtom.com
cloudflared tunnel create laika                          # note the tunnel ID printed
cloudflared tunnel route dns laika laika.jeromtom.com   # permanent DNS CNAME
```

Create `~/.cloudflared/config.yml` (replace `<TUNNEL-ID>` with the ID from above):
```yaml
tunnel: laika
credentials-file: /Users/jeromtom/.cloudflared/<TUNNEL-ID>.json
ingress:
  - hostname: laika.jeromtom.com
    service: http://localhost:8000
  - service: http_status:404
```

Set `PUBLIC_BASE_URL=https://laika.jeromtom.com` in your `.env`. This step is one-time — the DNS record and tunnel credentials persist.

### 4. Configure ElevenLabs agent
- Create agent at https://elevenlabs.io/app/conversational-ai
- Paste the system prompt from `backend/agent_prompt.py`
- Register these server tools (all POST, body is JSON):

| Tool | Endpoint | Parameters |
|---|---|---|
| `navigate_to` | `POST https://laika.jeromtom.com/webhook/navigate` | `destination_query: string` |
| `register_guest` | `POST https://laika.jeromtom.com/webhook/register-guest` | `guest_name: string`, `visitor_type: string` |
| `check_person` | `POST https://laika.jeromtom.com/webhook/check-person` | `person_name: string` |
| `show_event` | `POST https://laika.jeromtom.com/webhook/show-event` | `event_query: string` |

- Copy the Agent ID into `.env` as `ELEVENLABS_AGENT_ID`

### 5. Run
```bash
./start.sh
```

This starts the Cloudflare Tunnel and the backend together. On Ctrl+C both processes exit cleanly.

Open doorbell screen on your laptop, signage screen on teammate's laptop. Click 🔔 and speak.

## Latency

End-to-end ring-to-display target: **< 500 ms** — live latency shown on the signage screen after each navigation.

| Leg | Typical |
|---|---|
| ElevenLabs STT + intent | ~300 ms |
| CF Tunnel webhook leg | ~15 ms |
| Fuzzy match | < 5 ms |
| WebSocket broadcast | < 5 ms (LAN) |
| Browser DOM update | < 16 ms |

## Demo modes

Laika has three modes, selected by env vars:

| Mode  | `GO2_WS_URL`              | `DOG_CAMERA_ENABLED` | `FOXGLOVE_SIM` | Camera source                       | Use                       |
|-------|---------------------------|----------------------|----------------|-------------------------------------|---------------------------|
| stub  | `stub`                    | `0`                  | `0`            | none                                | offline dev / CI          |
| phone | `ws://localhost:8765` *   | `1` (default)        | `1` (Task 6+)  | Iriun virtual webcam                | hackathon demo            |
| go2   | `ws://<robot-ip>:8765`    | `0`                  | `0`            | `http://<robot-ip>:8080/latest.jpg` | HOIV deployment           |

\* Default when `GO2_WS_URL` is unset.

### Phone-as-dog setup

1. Install **Iriun Webcam** on the Android phone, run it; install the Iriun macOS client and confirm the phone shows up as a virtual webcam.
2. `IRIUN_DEVICE_INDEX` defaults to `0`; bump it (e.g. `IRIUN_DEVICE_INDEX=1`) if a different webcam shows up.
3. Open `http://<laptop-ip>:8000/static/dog.html` on the phone in Chrome.
4. Tap **Grant sensors**, then tap **Set origin** while facing the building's front entrance — that becomes map +x.
5. Open the signage screen at `http://<laptop-ip>:8000/static/index.html?view=signage` on a second laptop. You'll see the phone's camera as a PiP and a moving orange dot as the phone walks.

### Real-robot setup

Set `GO2_WS_URL=ws://<robot-ip>:8765` and `FOXGLOVE_SIM=0`. Restart the backend — no other code changes.

## Go2 Integration

Foxglove WebSocket Protocol v1, `geometry_msgs/PoseStamped` published on `/goal_pose` with `frame_id="map"`. Compatible with the official Go2 bridge described in the integration guide. See `backend/go2_client.py::Go2Client`.

## Tests
```bash
pytest -v
```

## Tech Stack

- **Voice AI** — ElevenLabs Conversational AI (Laika agent, v3 audio tags)
- **Backend** — FastAPI + WebSocket push
- **Directory matching** — rapidfuzz fuzzy search over rooms / people / events
- **Guest memory** — in-memory registry (Redis-ready interface)
- **Frontend** — Vanilla JS, Canvas LiDAR map, ElevenLabs WebSocket audio
- **Robot** — Unitree Go2 via Foxglove WebSocket bridge (stub when offline)
