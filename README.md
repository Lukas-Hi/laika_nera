# Laika

AI-powered voice concierge that turns a doorbell ring into a hands-free welcome experience and updates 4K digital signage in under 150 ms.

A submission for **START Hack Vienna '26**, built for the case provided by **Home of Innovation Vienna (HOIV)**.

---

## About

HOIV's entrance desk is a "NOT reception", which hosts investors, founders, and visitors without having a standard receptionist to guide them. Laika acts as the software brain of the welcome experience: unlocking hands-free check-ins and signage navigation. It greets guests in a warm Russian-accented dog persona, parses visitor requests via ElevenLabs Conversational AI, performs local fuzzy directory matching, and updates a 4K digital signage screen in under 150 ms, while optionally dispatching navigation goals to a Unitree Go2 robot dog.

## The challenge

We were challenged to design an interactive, low-latency greeting and navigation system for the HOIV entrance. The objective was to create a seamless visitor interface that functions with minimal latency (end-to-end ring-to-display target of < 500 ms) and interfaces with the Unitree Go2 robot dog for physical navigation, even when physical robot hardware is offline or during testing.

## What we built

- **ElevenLabs Concierge Voice Agent**: Configured with custom tool calling and expressive v3 audio tags.
- **Sub-150ms WebSocket Digital Signage**: Synchronized 4K visual map and guidance screens.
- **Agent Knowledge Sync Script**: Automatically syncs prompts and local markdown files (`laika_kb.md`) to ElevenLabs.
- **Unitree Go2 ROS 2 Navigation**: Foxglove WebSocket Protocol client publishing goals to `/goal_pose`.
- **Phone-as-Dog Simulator**: Web-based phone IMU streaming for physical simulator takeover and camera MJPEG streaming.
- **Comprehensive Test Suite**: Automated coverage for webhooks, fuzzy matching, and WebSocket events.

## Demo

- Public Doorbell View: https://laika.jeromtom.com/static/index.html?view=doorbell
- Public Dual View: https://laika.jeromtom.com/static/index.html?view=dual
- Public Signage View: https://laika.jeromtom.com/static/index.html?view=signage
- Demo Video: [Insert Demo Video Link here (e.g., YouTube/Loom/Vimeo)]

---

## Getting started

### Prerequisites

- Python 3.11+
- `cloudflared` (for Cloudflare Tunnels)
- A webcam (or Iriun virtual webcam for phone-as-dog mode)

### Setup

```bash
# 1. Clone the repository
git clone https://github.com/jeromtom/laika.git
cd laika

# 2. Configure environment
cp .env.example .env
# fill in the required values (see .env.example)

# 3. Install / build
pip install -r requirements.txt
```

### Run

To start the Cloudflare tunnel and the FastAPI backend together:

```bash
./start.sh
```

Then open the doorbell screen on your laptop (`http://localhost:8000/static/index.html?view=doorbell`) and the signage screen on a teammate's laptop (`http://<your-ip>:8000/static/index.html?view=signage`).

---

## Project structure

```
.
├── backend/
│   ├── main.py             # FastAPI backend with webhooks, WebSockets, and camera streams
│   ├── go2_client.py       # Foxglove WebSocket / ROS2 robot navigation interface
│   ├── sync_agent.py       # ElevenLabs prompt & knowledge base sync utility
│   ├── agent_prompt.py     # System prompt template for ElevenLabs agent
│   ├── hoiv_directory.json # Room, event, and people directory data
│   └── knowledge/
│       └── laika_kb.md     # Local Markdown knowledge base synced to ElevenLabs
├── static/                 # Frontend assets (HTML, CSS, JS)
│   ├── index.html          # Dual-view client (doorbell and signage views)
│   ├── dog.html            # Web-based phone IMU sensor simulator
│   ├── app.js              # Frontend logic and WebSocket handlers
│   ├── doorbell.js         # Doorbell view component
│   ├── signage.js          # Signage and canvas LiDAR map rendering
│   └── styles.css          # Core CSS styling
├── tests/                  # Pytest suite for FastAPI and helper functions
├── SUBMISSION.md           # Submission details matching the Tally form
├── LICENSE                 # MIT License file
└── requirements.txt        # Python dependencies
```

## Configuration

Document the environment variables / settings the project needs. **Never commit secrets** — keep them in `.env` (which is git-ignored) and provide a `.env.example`.

### Env Variables

- `ELEVENLABS_API_KEY`: API key to sync prompt and knowledge base.
- `ELEVENLABS_AGENT_ID`: Conversational AI agent ID.
- `PUBLIC_BASE_URL`: Public HTTPS URL (usually Cloudflare Tunnel URL) for webhooks.
- `GO2_WS_URL`: WebSocket URL for the Unitree Go2 (defaults to `ws://localhost:8765`, set to `stub` to run offline/CI).

### Cloudflare Tunnel Setup (one-time)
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

Set `PUBLIC_BASE_URL=https://laika.jeromtom.com` in your `.env`.

### Configure ElevenLabs agent
- Create agent at https://elevenlabs.io/app/conversational-ai
- Register these server tools (all POST, body is JSON):

| Tool | Endpoint | Parameters |
|---|---|---|
| `navigate_to` | `POST https://laika.jeromtom.com/webhook/navigate` | `destination_query: string` |
| `register_guest` | `POST https://laika.jeromtom.com/webhook/register-guest` | `guest_name: string`, `visitor_type: string` |
| `check_person` | `POST https://laika.jeromtom.com/webhook/check-person` | `person_name: string` |
| `show_event` | `POST https://laika.jeromtom.com/webhook/show-event` | `event_query: string` |

- Copy the Agent ID into `.env` as `ELEVENLABS_AGENT_ID`
- Run the sync script to upload prompt and knowledge base:
  ```bash
  python backend/sync_agent.py
  ```

---

## Architecture & assumptions

### Flow Diagram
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

### Key Assumptions
- Visitors interact in English (the prompt and knowledge base are English-centric).
- Low network latency for WebSocket signaling and stream proxying to ensure under-150ms screen response times.
- Physical robot uses Foxglove WebSocket Protocol v1 bridge to consume `/goal_pose` messages.

---

## Troubleshooting

- **Problem: ElevenLabs agent doesn't trigger tool calls**  
  *Fix:* Verify that `PUBLIC_BASE_URL` in `.env` is set correctly and the Cloudflare Tunnel is running. Check FastAPI backend logs for incoming webhook requests.
- **Problem: No robot connected or ws error**  
  *Fix:* If you are not connected to the real robot, ensure `GO2_WS_URL` is either empty (defaults to phone simulator) or set to `stub` (offline mode for local tests).
- **Problem: Audio lag or connection drop**  
  *Fix:* Make sure both laptops are on the same local network, or check internet connectivity since Conversational AI requires WAN communication.

---

## Team

- Jerom Tom — Team Leader & Core Developer

## Submission

- Track: **HOIV Robo Dog** · Case partner: **Home of Innovation Vienna**
- Submitted to the START Hack Vienna '26 GitHub organisation.

## License

Released under the MIT License — see [`LICENSE`](LICENSE).
