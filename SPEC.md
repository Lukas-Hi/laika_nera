# Laika — Specification

> **Reverse-engineered specification.** This document is compiled backwards from
> the existing implementation and project documents (`README.md`,
> `SUBMISSION.md`, `ARCHITECTURE_ELEVENLABS.md`, `VENUE_LAYOUT.md`, `backend/`).
> It records **what exists**; decisions that are not yet implemented are
> explicitly marked **Target**.

---

## Soul

The Home of Innovation Vienna (HOIV) entrance desk is a **"NOT reception"**: it
hosts investors, founders, and visitors without a standard receptionist to
guide them (source: `README.md` §About).

Laika acts as the software brain of the welcome experience: an AI-powered voice
concierge that turns a doorbell ring into a hands-free welcome experience —
greeting guests, parsing visitor requests via ElevenLabs Conversational AI,
performing local fuzzy directory matching, and updating a 4K digital signage
screen in under 150 ms, while optionally dispatching navigation goals to a
Unitree Go2 robot dog (source: `README.md` §About, one-line pitch).

Built for the **HOIV Robo Dog** track at START Hack Vienna '26 (case partner:
Home of Innovation Vienna + proximata).

---

## Current State vs. Target — read this first

| Area | Current (this repo) | Target |
|---|---|---|
| Intercom | **Direct connection to the door intercom was NOT achieved.** Conversations ran simulated: browser microphone/speaker (doorbell view) ↔ ElevenLabs; the doorbell ring was simulated in the UI. | Real two-way audio over the building's Ring Intercom, per the nera reference implementation (see *Intercom Hardware Path*). |
| ElevenLabs session | Browser-side: frontend fetches a signed URL from `POST /api/v1/start-session` and connects to ElevenLabs directly. | Server-side ConvAI session, so the backend can bridge intercom audio (required for the door path). |
| Persona | Russian-accented dog concierge ("Laika", soft Russian warmth) — see `ARCHITECTURE_ELEVENLABS.md` §1 on `main`. | Friendly German male voice (see *Persona*; lands with branch `fix/persona-german-voice`). |
| Language | English-centric (prompt and knowledge base, per `README.md` §Key Assumptions). | German-first with visitor-selectable languages (see *Language Policy*). |

Everything else in this SPEC describes the implemented state unless marked Target.

---

## The Load-Bearing Architecture Decision

The original design was a STT → LLM → TTS pipeline (Whisper → Claude →
ElevenLabs TTS, ~950 ms processing after the user finished speaking). It was
replaced by a single **ElevenLabs Conversational AI agent** that handles STT,
intent, dialogue, and voice in one streaming loop, and calls the backend only
as server tools (source: `ARCHITECTURE_ELEVENLABS.md`):

```
Visitor speaks
     │
     ▼
ElevenLabs Conversational AI  ◄──── signed_url from POST /api/v1/start-session
     │  HTTP POST tool calls (navigate_to, register_guest, check_person, show_event, …)
     ▼
laika.jeromtom.com  (Cloudflare Tunnel)
     │
     ▼
FastAPI backend  ──► rapidfuzz match (hoiv_directory.json)
     │               ──► in-memory guest registry
     │
     ├──► WebSocket broadcast → Signage screen  (< 5 ms, LAN, shows live latency)
     │
     └──► background tasks:
          ├─ Yodeck screen update
          └─ Go2 Foxglove WS navigation goal
```

The backend is never in the audio path — the browser connects to ElevenLabs
directly via a signed WebSocket URL fetched from the backend
(source: `ARCHITECTURE_ELEVENLABS.md` §Implementation: FastAPI Backend).

### Latency budget

Source: `ARCHITECTURE_ELEVENLABS.md` §Latency Analysis.

| Stage | Budget | Notes |
|-------|--------|-------|
| ElevenLabs STT + intent | ~300 ms | Streaming, parallel |
| CF Tunnel webhook round-trip | ~15 ms | laika.jeromtom.com → localhost |
| Fuzzy match (rapidfuzz) | < 5 ms | In-memory |
| WebSocket broadcast to signage | < 5 ms | LAN, direct IP |
| Browser DOM update | < 16 ms | One frame |
| **Total ring-to-display** | **< 500 ms** | Live latency shown on signage |

The webhook → signage segment targets < 150 ms (source: `README.md`,
`SUBMISSION.md`).

---

## Scope (v1 / Hackathon)

### In (implemented)

- **ElevenLabs Concierge Voice Agent** with server tools and expressive v3
  audio tags (source: `SUBMISSION.md` §10).
- **Server tool webhooks** (FastAPI, `backend/main.py`). Core four
  (`SUBMISSION.md` §10): `navigate_to` (`/webhook/navigate`),
  `register_guest` (`/webhook/register-guest`), `check_person`
  (`/webhook/check-person`), `show_event` (`/webhook/show-event`).
  Additional implemented webhooks (`backend/main.py`): `web_search`
  (`/webhook/web-search`), `current_schedule` (`/webhook/current-schedule`),
  `show_image` (`/webhook/show-image`), `/webhook/firecrawl-monitor`.
- **Sub-150 ms WebSocket digital signage** (`/ws/display`); views `doorbell`,
  `signage`, `dual`; canvas map of the HOIV venue per `VENUE_LAYOUT.md`
  (740×200 grid, floors 0/1/2/4).
- **Yodeck Digital Signage API** for remote TV display updates
  (`backend/yodeck.py`, background task).
- **Unitree Go2 ROS 2 navigation**: Foxglove WebSocket Protocol v1 client
  (`backend/go2_client.py`) publishing `geometry_msgs/PoseStamped` goals to
  `/goal_pose`; `GO2_WS_URL=stub` for offline/CI (source: `README.md`,
  `SUBMISSION.md` §11).
- **Phone-as-Dog simulator**: phone IMU streamed over WebSockets
  (`/ws/dog/imu`) moves a dot on the canvas map; camera proxied as MJPEG via
  `/dog/cam-stream` (DroidCam) with a Busy Takeover overlay
  (source: `SUBMISSION.md` §11, `backend/main.py`).
- **Agent knowledge sync** (`backend/sync_agent.py`): syncs system prompt and
  `backend/knowledge/laika_kb.md` to the ElevenLabs agent via
  `/v1/convai/knowledge-base`, `usage_mode: "auto"`
  (source: `ARCHITECTURE_ELEVENLABS.md` §1).
- **Guest registry**: in-memory, populated via `register_guest`; returning
  guests get a personalized flow via `dynamic_variables` (`guest_name`,
  `visitor_type`) in the conversation initiation payload
  (source: `ARCHITECTURE_ELEVENLABS.md` §1 Personalization).
- **Deployment**: backend on the demo laptop behind a Cloudflare Tunnel
  (`laika.jeromtom.com`); `./start.sh` starts cloudflared + uvicorn.
- **Test suite**: pytest coverage for webhooks, fuzzy matching, WebSocket
  events, Go2 client/simulator, schedule, Yodeck (`tests/`).

### Not achieved / simulated in this repo

- **Door intercom connection.** The direct dial-in to the building's
  intercom did not work; all voice conversations ran through the browser
  microphone/speaker, and the doorbell ring was simulated.

### Out (v1)

- Persistent storage — guest registry and dog state are in-memory only.
- Account system or visitor authentication.
- Multi-venue support — directory and map are HOIV-specific.
- Real receptionist workflows (badge printing, calendar integration).
- Facial recognition check-in (future enhancement,
  `ARCHITECTURE_ELEVENLABS.md` §2.D).
- Client-side tools protocol (latency optimization candidate,
  `ARCHITECTURE_ELEVENLABS.md` §2.C).

---

## Intercom Hardware Path (Target — adopted from the nera reference)

The sibling team's repo **`nera-the-robo-dog`**
(https://github.com/sercinci/nera-the-robo-dog, public) achieved real two-way
audio over the building's **Ring Intercom** (audio-only,
`intercom_handset_audio`). Laika adopts this hardware-communication path as
Target. Three layers (only the hardware path is adopted — nera's venue
mapping, routing, and system prompt are explicitly not):

1. **Patched `ring-client-api`** — vendored fork of `dgreif/ring` v14.3.0
   (`packages/ring-client-api/`, patches documented in `VENDORED.md`):
   - `RingIntercom.startLiveCall()` — a buzzer *ding* provisions a
     short-lived, audio-only WebRTC session (stock library supports live
     audio only on cameras).
   - `transcodeReturnAudio({ inputStream, endCallOnFinish: false, onFinished })`
     — streaming talk-back that keeps the call open for multi-turn
     conversation.
   - `RingCamera` → structural `StreamingDevice` generalization.
2. **`packages/door-intercom/`** — the door as a clean two-way audio device:
   `onDing` → open call; visitor audio via ffmpeg as mono PCM s16le 16 kHz
   (`onAudioChunk`); queued `speak()` (WAV/MP3 → door speaker); `unlock()`;
   `endCall()`. Two hardware quirks the code must handle:
   - Ring **re-mutes the door speaker after every utterance** — the speaker
     is re-activated ungated (`camera_options {stealth_mode:false}`) on call
     open and before *every* `speak()`, otherwise only the first turn is
     audible.
   - Audio sent before the WebRTC connection state is `connected` is
     dropped — the conversation is gated on that event.
3. **Door bridge** (`apps/orchestrator/src/intercom/door-bridge.ts` +
   `agent/convai-ws.ts`) — a **server-side** ElevenLabs ConvAI WebSocket
   session bridged to the door audio:
   - **Half-duplex:** the door mic is muted while the agent speaks
     (the door speaker would echo back into the agent).
   - Gain ×3 amplification for the quiet intercom speaker.
   - Silence watchdog on open-mic time: one "are you still there?" check-in,
     then goodbye and hang-up.
   - `open_door` tool → `unlock()`.
   - The Ring refresh token **rotates on every use** and is persisted to a
     gitignored `.ring-token` file.

Config: `RING_REFRESH_TOKEN` (generated with the fork's `ring-auth-cli.js`),
optional `RING_INTERCOM_DEVICE_ID`.

**Architectural consequence for Laika:** the door path requires the
ElevenLabs session to run **server-side** (Laika currently connects
browser-side via signed URL) so the backend can bridge intercom audio in/out.

**Deferred decision:** port the door path to Python/FastAPI vs. run the nera
orchestrator as a sidecar process.

---

## Language Policy (Target)

Decision by Gerald Pögl, 2026-06-11 — supersedes the current English-centric
implementation (`README.md` §Key Assumptions):

- The intercom conversation defaults to **German**.
- If the visitor evidently has trouble understanding, the agent offers to
  switch languages.
- **MVP:** English as the alternative.
- **Next stage:** the languages most commonly spoken in Vienna — besides DE
  and EN e.g. Croatian, Bosnian, Turkish, etc. The visitor simply states
  which language they want to communicate in.

---

## Architecture

### Components

- **Backend** — FastAPI (Python 3.11+), `backend/`:
  - `main.py` — app, webhooks, WebSockets (`/ws/display`, `/ws/dog/goal`,
    `/ws/dog/imu`), camera proxy (`/dog/cam-*`), session endpoint, status/
    monitor APIs, static mount.
  - `directory.py` — directory loading + rapidfuzz fuzzy matching.
  - `agent_prompt.py` — system prompt (persona, hard rules, procedures).
  - `sync_agent.py` — ElevenLabs prompt & knowledge base sync.
  - `go2_client.py` — Foxglove WS / ROS 2 navigation interface.
  - `foxglove_sim.py`, `dog_state.py` — simulator and dog state.
  - `schedule.py` — time-aware event schedule for `current_schedule`.
  - `yodeck.py` — Yodeck screen updates.
  - `firecrawl_service.py` — web search + Firecrawl monitor.
- **Frontend** — static HTML/JS in `frontend/`, mounted at `/static`:
  dual-view client (`index.html`: doorbell + signage views), dog view
  (`dog.html`: phone IMU simulator), `data/` (lidar walls, robot trajectory).
- **External services** — ElevenLabs Conversational AI, Yodeck API,
  Cloudflare Tunnel, Foxglove WS bridge on the Go2.

### Environment

Source: `README.md` §Env Variables, `.env.example`.

| Variable | Purpose |
|---|---|
| `ELEVENLABS_API_KEY` | Sync prompt and knowledge base |
| `ELEVENLABS_AGENT_ID` | Conversational AI agent ID |
| `PUBLIC_BASE_URL` | Public HTTPS URL (Cloudflare Tunnel) for webhooks |
| `GO2_WS_URL` | Go2 WebSocket URL; `stub` = offline/CI |

Target additions for the door path: `RING_REFRESH_TOKEN`,
`RING_INTERCOM_DEVICE_ID` (see Intercom Hardware Path).

Secrets live in `.env` (git-ignored); `.env.example` documents them.

---

## Data

- **`hoiv_directory.json`** — room, event, and people directory; matching
  source for `navigate_to` / `check_person` / `show_event` (rapidfuzz,
  in-memory).
- **`backend/knowledge/laika_kb.md`** — unified Markdown knowledge base:
  START Hack Vienna 2026 scheduling, emergency info, color-coded wristbands,
  sponsor details, activities, sleeping/rest areas, START Vienna organization
  boards (source: `ARCHITECTURE_ELEVENLABS.md` §1).
- **`VENUE_LAYOUT.md`** — digital-twin room blueprint (740×200 grid,
  ~15.9 px/m, building ~46.5 m × ~12.6 m); room coordinates live in the
  frontend `hoivRooms` array.
- **Guest registry** — in-memory dictionary, populated at runtime.

---

## Persona

### Current (`main`)

Russian-accented dog concierge: Laika as a friendly, high-energy dog
concierge with a soft Russian warmth, expressive v3 audio tags
(source: `ARCHITECTURE_ELEVENLABS.md` §1, `backend/agent_prompt.py` on `main`).

### Target (decision by Gerald Pögl, 2026-06-11 — lands with branch `fix/persona-german-voice`)

- **Accent/Persona:** A friendly German male voice, aged 40–50, speaking
  clear Standard German with no strong regional accent. Sounds like a
  professional film dubbing actor—warm, confident, trustworthy, and subtly
  charismatic. Calm speaking pace, clear articulation, natural intonation.
  Embodies a welcoming host with a modern, innovative, premium character.
  Avoids radio-announcer delivery, commercial advertising tones, or
  artificial enthusiasm. Feels like the reception voice of an exclusive
  innovation hub.
- **Format constraints:** strictly limited to a maximum of 15 words per
  response.
- **Vocal delivery:** response prefixing via exactly one voice emotion tag
  (e.g. `[excited]`, `[sighs]`, `[laughs]`, or `[whispers]`).
- **Intent/rule handling:** hard rules prohibiting the narration of tool
  calls and restricting discussion strictly to HOIV Vienna topics.

---

## Repository Layout

```
.
├── SPEC.md                    ← this file (reverse-engineered, Current vs Target)
├── README.md                  ← setup, configuration, troubleshooting
├── SUBMISSION.md              ← START Hack Vienna '26 submission form
├── ARCHITECTURE_ELEVENLABS.md ← architecture rationale + ElevenLabs config
├── VENUE_LAYOUT.md            ← HOIV digital-twin room blueprint
├── hoiv_directory.json        ← rooms / people / events directory
├── requirements.txt, pytest.ini, start.sh, .env.example
├── backend/                   ← FastAPI app (see Architecture)
├── frontend/                  ← index.html (dual view), dog.html (simulator), data/
├── tests/                     ← pytest suite
└── docs/                      ← additional documentation
```

---

## Process

Changes arrive via topic feature branches and pull requests against `main`;
`main` is never pushed directly.

---

## Decisions Locked

| Area | Decision |
|------|----------|
| Voice stack | ElevenLabs Conversational AI agent (replaces Whisper → Claude → TTS pipeline) |
| Latency | Ring-to-display < 500 ms; webhook-to-signage < 150 ms; live latency shown on screen |
| Matching | Local fuzzy matching (rapidfuzz) against `hoiv_directory.json`, in-memory |
| Signage | WebSocket broadcast on LAN (`/ws/display`) + Yodeck API as background task |
| Robot | Unitree Go2 via Foxglove WS Protocol v1, `/goal_pose` (`PoseStamped`); stub mode for offline/CI |
| Hardware stand-in | Phone-as-dog: IMU over WS + MJPEG camera proxy with Busy Takeover overlay |
| Intercom hardware (Target) | Ring Intercom via patched `ring-client-api` + half-duplex door bridge, per nera reference |
| ElevenLabs session (Target) | Server-side ConvAI session for the door path |
| Persona (Target) | Friendly German male voice, 40–50, Standard German, film-dubbing quality; max 15 words, one emotion tag, no tool-call narration |
| Language (Target) | German default, switch on visitor difficulty; MVP +EN; later most-spoken Vienna languages |
| KB delivery | Local markdown synced via `sync_agent.py` (`usage_mode: "auto"`) |
| Deployment | Local laptop + Cloudflare Tunnel (`laika.jeromtom.com`), `./start.sh` |
| Persistence | None — in-memory registry and state |
| Testing | pytest suite; stub modes keep tests offline-capable |
| License | MIT |

## Decisions Deferred

- Door path implementation form: port to Python/FastAPI vs. nera orchestrator as sidecar.
- Demo video (placeholder in `README.md` / `SUBMISSION.md`).
- Direct Go2 hardware access (limited during the hackathon; stand-in mode built instead).
- Client-side tools protocol (would cut 150–300 ms; `ARCHITECTURE_ELEVENLABS.md` §2.C).
- Turn-taking eagerness / VAD tuning, soft-timeout filler sounds (`ARCHITECTURE_ELEVENLABS.md` §2.A).
- Modular knowledge base documents (`schedule.md`, `rules.md`, `sponsors.md`; §2.B).
- Persistent returning-guest identification (local storage or facial check-in; §2.D).
