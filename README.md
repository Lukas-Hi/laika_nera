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

### 3. Expose backend for ElevenLabs webhooks
```bash
ngrok http 8000
```

### 4. Configure ElevenLabs agent
- Create agent at https://elevenlabs.io/app/conversational-ai
- Paste the system prompt from `backend/agent_prompt.py`
- Register these server tools (all POST, body is JSON):

| Tool | Endpoint | Parameters |
|---|---|---|
| `navigate_to` | `POST /webhook/navigate` | `destination_query: string` |
| `register_guest` | `POST /webhook/register-guest` | `guest_name: string`, `visitor_type: string` |
| `check_person` | `POST /webhook/check-person` | `person_name: string` |
| `show_event` | `POST /webhook/show-event` | `event_query: string` |

- Copy the Agent ID into `.env` as `ELEVENLABS_AGENT_ID`

### 5. Run
```bash
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Open doorbell screen on your laptop, signage screen on teammate's laptop. Click 🔔 and speak.

## Latency

End-to-end ring-to-display target: **< 500 ms**

| Leg | Typical |
|---|---|
| ElevenLabs STT + intent | ~300 ms |
| Fuzzy match | < 5 ms |
| WebSocket broadcast | < 5 ms (LAN) |
| Browser DOM update | < 16 ms |

Latency of the last update is shown live on the signage screen.

## Go2 Integration

Set `GO2_WS_URL=ws://<robot-ip>:8765` when on the robot's Wi-Fi.
Navigation goals use the Foxglove WebSocket bridge with CDR-encoded `geometry_msgs/PoseStamped`.
When `GO2_WS_URL` is unset the goal is logged only (stub mode).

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
