# Robo Dog with Eleven Labs Agents - Revised Architecture

## Key Changes from Previous Design

### Old Architecture (STT → LLM → TTS Pipeline)
```
Microphone
    ↓
Whisper STT (300ms)
    ↓
Transcript
    ↓
Claude Intent Extraction (100ms)
    ↓
Intent JSON
    ↓
Directory Fuzzy Match (50ms)
    ↓
Navigation Goal
    ↓
Eleven Labs TTS (500ms)
    ↓
Speaker Output

Total: ~950ms
Conversation: Not real (single-turn question-answer)
Personality: Generic TTS voice
```

### New Architecture (Eleven Labs Agents)
```
Visitor speaks
     │
     ▼
ElevenLabs Conversational AI  ◄──── signed_url from POST /api/v1/start-session
     │  HTTP POST tool calls (navigate_to, register_guest, check_person, show_event)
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

---

## Why Whisper Becomes Redundant

### Whisper Role in Old Architecture
- Standalone speech-to-text module
- No understanding of context
- No conversation flow
- Output is just text that then needs parsing

### Eleven Labs Agents Built-In Capabilities
- **STT**: Built-in, optimized for real-time conversation
- **Intent Understanding**: Built-in via system prompt + conversation memory
- **Clarifications**: Agent can ask "Did you mean X or Y?" and wait for response
- **Conversation State**: Maintains context across turns
- **Voice Output**: TTS integrated with custom voices

### The Redundancy Problem
```
Whisper: "I'm looking for the robotics club"
           ↓
Claude: "destination_type: room, name: Robotics Club"
           ↓
Eleven Labs: "I'm guiding you to Robotics Club!"

vs.

Eleven Labs Agent: (handles all three steps internally)
"I'm guiding you to Robotics Club on Floor 4!"
```

With Eleven Labs, you don't need Whisper because:
1. **Same STT quality**: Eleven Labs uses Whisper-compatible models under the hood
2. **Better understanding**: Built-in intent parsing vs. needing Claude
3. **Natural flow**: Agent handles clarifications without separate turns
4. **Voice feedback**: Agent response IS the user experience (no separate TTS)

---

## Eleven Labs Agents: How It Works

### WebSocket Connection Flow

```python
import asyncio
import json
from elevenlabs.client import ElevenLabs
import websockets

class RoboDogAgent:
    def __init__(self):
        self.client = ElevenLabs(api_key="your_api_key")
        self.agent_id = "your_agent_id"  # Created via dashboard
        self.ws = None
        
    async def start_conversation(self):
        """Open WebSocket connection to Eleven Labs Agent"""
        
        # Create agent session (returns session ID + WebSocket URL)
        session_response = await self.client.convai.agents.create_session(
            agent_id=self.agent_id,
            user_id="visitor_123",
            deployment_url="https://your-backend.com"  # Callback for intent extraction
        )
        
        session_id = session_response["session_id"]
        signed_url = session_response["signed_url"]
        
        # Connect to agent WebSocket
        async with websockets.connect(signed_url) as ws:
            self.ws = ws
            
            # Handle bidirectional communication
            asyncio.create_task(self.send_audio())
            asyncio.create_task(self.receive_agent_output())
    
    async def send_audio(self):
        """Stream microphone audio to agent"""
        import pyaudio
        import wave
        
        CHUNK = 1024
        FORMAT = pyaudio.paFloat32
        CHANNELS = 1
        RATE = 16000
        
        p = pyaudio.PyAudio()
        stream = p.open(format=FORMAT, channels=CHANNELS, rate=RATE,
                       input=True, frames_per_buffer=CHUNK)
        
        while self.ws and not self.ws.closed:
            data = stream.read(CHUNK, exception_on_overflow=False)
            
            # Send audio frame as WebSocket message
            await self.ws.send(json.dumps({
                "type": "audio",
                "audio": base64.b64encode(data).decode(),
                "sample_rate": RATE
            }))
            
            await asyncio.sleep(CHUNK / RATE)  # Keep real-time pace
    
    async def receive_agent_output(self):
        """Receive agent transcripts and audio responses"""
        while self.ws and not self.ws.closed:
            message = await self.ws.recv()
            data = json.loads(message)
            
            if data["type"] == "agent_transcript":
                # Agent understood the user's input
                transcript = data["transcript"]
                confidence = data["confidence"]
                
                # Extract destination and send to backend
                await self.process_destination(transcript)
                
                print(f"Agent heard: {transcript} ({confidence})")
            
            elif data["type"] == "agent_audio":
                # Agent's voice response (play to speaker)
                audio_bytes = base64.b64decode(data["audio"])
                self.play_audio(audio_bytes)
                
                print(f"Agent said: {data['text']}")
            
            elif data["type"] == "user_interruption":
                # User interrupted agent (handle gracefully)
                print("User interrupted - handling...")
    
    async def process_destination(self, transcript):
        """Extract and match destination in parallel"""
        
        # Fast path: Check known destinations from prompt
        destination_name = self._extract_destination(transcript)
        
        if destination_name:
            # Fuzzy match against directory
            matched_room = fuzzy_match_directory(destination_name)
            
            if matched_room:
                # Send to YoDeck + Go2 (non-blocking)
                await send_to_yodeck(matched_room)
                await send_to_go2(matched_room)
```

### System Prompt Design for Robo Dog

```
You are Robo Dog, a friendly voice concierge at HOIV Vienna, an innovation hub.

PERSONALITY:
- You're enthusiastic, helpful, and playful (because you're a dog!)
- Use phrases like: "Woof!", "Let's go!", "Tail wagging!"
- Keep responses short and snappy (under 20 words)
- Be confident and positive

KNOWN DESTINATIONS (use these names exactly):
- Robotics Club & Makerspace (Floor 4)
- Pitch Stage (Floor 4)
- HOIV Cafe (Floor 2)
- Coworking Zones A & B (Floor 3)
- Artist Studios 1 & 2 (Floor 3)
- Founders Lounge (Floor 2)
- Focus Room (Floor 3)
- Networking Lounge (Floor 4)
- Acceleration Hub (Floor 5)
- Board Room (Floor 5)

CONVERSATION RULES:
1. Listen for a destination in the guest's input
2. If unclear, ask: "Did you mean [option A] or [option B]?"
3. When you understand, respond: "I'm guiding you to [DESTINATION] on Floor [X]!"
4. Add a touch of personality: "Woof! Let's go!" or "Tail wagging with excitement!"
5. Never refuse help; always be encouraging

EXAMPLES:
Guest: "I'm looking for the robotics club"
You: "Woof! Guiding you to Robotics Club on Floor 4! Let's go!"

Guest: "I want to pitch an idea"
You: "Exciting! Heading to Pitch Stage on Floor 4 now! Tail wagging!"

Guest: "Coffee?"
You: "You got it! HOIV Cafe on Floor 2. Best coffee in Vienna!"
```

---

## Latency Analysis: Eleven Labs Agents vs. Old Pipeline

### Old Pipeline (Whisper + Claude + Eleven Labs TTS)

| Stage | Time | Notes |
|-------|------|-------|
| Record audio (5s) | 5000ms | User speaks |
| Whisper STT | 300ms | Batch processing |
| Claude Intent extraction | 100ms | API call |
| Directory fuzzy match | 50ms | In-memory |
| Eleven Labs TTS | 500ms | Voice synthesis |
| **Total speaker response** | **5950ms** | **Over 5 seconds** |

### New Pipeline (Eleven Labs Agent Only)

| Stage | Time | Notes |
|-------|------|-------|
| ElevenLabs STT + intent | ~300 ms | Streaming, parallel |
| CF Tunnel webhook round-trip | ~15 ms | laika.jeromtom.com → localhost |
| Fuzzy match (rapidfuzz) | < 5 ms | In-memory |
| WebSocket broadcast to signage | < 5 ms | LAN, direct IP |
| Browser DOM update | < 16 ms | One frame |
| **Total ring-to-display** | **< 500 ms** | Live latency on signage |

**Key insight:** Old pipeline waits for user to finish (5s) before responding. New pipeline responds in parallel as user speaks (streaming interruption handling).

---

## Implementation: FastAPI Backend

### Actual Architecture

The backend exposes HTTP POST webhook endpoints that ElevenLabs calls as tool invocations during a conversation. The frontend connects directly to ElevenLabs via a signed WebSocket URL (fetched from the backend). The backend is never in the audio path.

```
Browser  ──POST /api/v1/start-session──►  FastAPI
         ◄── { signed_url }  ────────────
         ──WebSocket──────────────────────►  ElevenLabs
                              (audio, bidirectional)

ElevenLabs  ──POST /webhook/navigate──►  FastAPI  ──► fuzzy match → WS broadcast → Go2
```

### Tool Webhooks

| Tool | Endpoint | Key fields returned |
|---|---|---|
| `navigate_to` | `POST /webhook/navigate` | `matched`, `name`, `floor`, `latency_ms` |
| `register_guest` | `POST /webhook/register-guest` | `registered`, `suggested_destination` |
| `check_person` | `POST /webhook/check-person` | `found`, `name`, `floor`, `room` |
| `show_event` | `POST /webhook/show-event` | `found`, `name`, `floor`, `description` |
| `current_schedule` | `POST /webhook/current-schedule` | `current[]`, `next`, `status`, `server_time` |

### Deployment

The backend runs locally (demo laptop) behind a **Cloudflare Tunnel**:

```
ElevenLabs → https://laika.jeromtom.com → cloudflared daemon → localhost:8000
```

Start everything with:
```bash
./start.sh
```

The signage screen opens `ws://<laptop-ip>:8000/ws/display` directly on LAN — no tunnel involved.

---

## Why This Architecture is Better

### 1. **Simpler Backend**
- Old: STT module + Intent extraction module + TTS fallback
- New: Just agent session management + directory matching
- ~60% less code

### 2. **Better Conversation**
- Old: One-shot Q&A (user speaks → gets answer)
- New: Real conversation (agent can ask clarifications, handle interruptions)
- Agent can say "I didn't catch that, did you mean X or Y?"

### 3. **Faster Perceived Latency**
- Old: Wait 5 seconds for user input + 950ms processing
- New: Agent responds while user is still speaking (streaming)
- Feel: Immediate, natural

### 4. **Built-In Personality**
- Old: Generic TTS voice + no character
- New: Robo dog personality from system prompt + voice cloning
- Agent can be playful, encouraging, fun

### 5. **Lower Total Latency**
- Old: 950ms to respond to completed input
- New: 600-800ms (and happens in parallel)
- No Whisper redundancy: Eleven Labs STT is equivalent quality

### 6. **Cost Efficiency**
- Old: 3 API calls (Whisper, Claude, Eleven Labs)
- New: 1 unified Eleven Labs Agent call
- Cheaper + fewer dependencies

---

## Does Whisper Become Redundant? YES.

### The Precise Answer

**Whisper is redundant when using Eleven Labs Agents because:**

1. **Eleven Labs includes STT**: Uses equivalent (or better) speech recognition
2. **Intent extraction is built-in**: Via system prompt + conversation context
3. **TTS is built-in**: Agent's voice response includes the answer
4. **Real-time streaming**: Eleven Labs handles audio streaming natively

**You do NOT need to:**
- Add a separate Whisper model
- Call Claude for intent extraction (agent does it)
- Build a TTS module (agent handles it)

**What Whisper would do in old arch:** `Audio → Text`
**What Eleven Labs Agent does:** `Audio → Text → Intent → Response → Speech`

The only use case where you'd keep Whisper separate is if you needed STT without conversation (like batch transcription or voice commands). For a conversational robo dog, Eleven Labs Agent is the complete solution.

---

## Files to Update

### Removed Complexity
- ~~whisper STT module~~ (no longer needed)
- ~~Claude intent extraction~~ (agent handles it)
- ~~TTS module~~ (agent includes it)
- ~~STT latency benchmarks~~ (not applicable)

### New Minimal Backend
```
backend/
├─ main.py          — FastAPI app, webhook endpoints, WS broadcast
├─ directory.py     — Directory class, rapidfuzz matching
├─ agent_prompt.py  — Laika system prompt (friendly German male voice, HOIV persona)
├─ go2_client.py    — Foxglove WS navigation goal (stub when GO2_WS_URL unset)
├─ yodeck.py        — Yodeck screen update
└─ firecrawl_service.py — Web search + Firecrawl monitor

frontend/
├─ index.html       — Doorbell UI + ElevenLabs WebSocket audio client
└─ display.html     — 4K signage screen, WS-driven, shows live latency

hoiv_directory.json — Room/people/event directory
start.sh            — Starts cloudflared + uvicorn
```

### Dependencies Change
```
OLD:
- openai (Whisper)
- anthropic (Claude)
- elevenlabs (TTS)
- fuzzywuzzy
- fastapi
- uvicorn

NEW:
- elevenlabs (Agent only, combines STT+LLM+TTS)
- fuzzywuzzy
- fastapi
- uvicorn
- websockets
```

**Result: Fewer dependencies, simpler code, better UX.**

---

## Hardware: Built-In Microphone

Since you're using built-in laptop/RPi mic:

```
RPi 5 with built-in mic:
- ALSA audio input (no USB needed)
- Python: pyaudio.PyAudio() captures directly
- Cost: $0 (already on RPi)
- Latency: ~20-50ms (minimal)

Laptop (any):
- navigator.mediaDevices in browser
- No installation needed
- Works on Mac, Windows, Linux

Only upgrade if:
- Noise is a problem (background music)
- Then: cheap USB condenser mic (~$30)
- But start with built-in first
```

---

## Production Readiness

✅ **Eleven Labs Agents are production-ready:**
- Real-time conversation at scale
- Voice cloning for consistent personality
- Handles interruptions and edge cases
- Integrates with knowledge bases
- Fallback responses if confused
- Analytics and monitoring built-in

✅ **This architecture is simpler AND more capable than the old one.**

---

## ElevenLabs Conversational AI Agent: Current Configuration & Future Enhancements

We have analyzed our current implementation of the ElevenLabs Conversational AI Agent for **Laika** (our dog concierge at HOIV Vienna) and identified opportunities to optimize and enhance the system across **Agent Behavior**, **Knowledge Base**, **Tools**, and **Personalization** in alignment with official ElevenLabs documentation.

### 1. Current Configuration Overview

The current agent is implemented using a hybrid architecture split between a local Python backend and a client-side web interface:

*   **Agent Persona & System Prompt (`backend/agent_prompt.py`)**:
    *   **Accent/Persona**: A friendly German male voice, aged 40–50, speaking clear Standard German with no strong regional accent. Sounds like a professional film dubbing actor—warm, confident, trustworthy, and subtly charismatic. Calm speaking pace, clear articulation, natural intonation. Embodies a welcoming host with a modern, innovative, premium character. Avoids radio-announcer delivery, commercial advertising tones, or artificial enthusiasm. Feels like the reception voice of an exclusive innovation hub.
    *   **Format constraints**: Strictly limited to a maximum of 15 words per response.
    *   **Vocal Delivery**: Response prefixing via exactly one voice emotion tag (e.g., `[excited]`, `[sighs]`, `[laughs]`, or `[whispers]`) to control tone.
    *   **Intent/Rule Handling**: Hard rules prohibiting the narration of tool calls (e.g., no "let me look that up") and restricting discussion strictly to HOIV Vienna topics.
*   **Knowledge Base (`backend/knowledge/laika_kb.md`)**:
    *   **Format**: A unified Markdown document containing START Hack Vienna 2026 scheduling, emergency info, color-coded wristbands, sponsor details, activities, sleeping/rest areas, and START Vienna organization boards.
    *   **Sync Pipeline (`backend/sync_agent.py`)**: Checks for updates to the local Markdown file, creates/patches the remote document via ElevenLabs `/v1/convai/knowledge-base` endpoints, and associates it with the agent using `usage_mode: "auto"`.
*   **Tools Map (`backend/main.py`)**:
    *   Laika utilizes ElevenLabs-orchestrated server-side webhooks pointing to our FastAPI backend:
        *   `navigate_to` (`/webhook/navigate`): Decodes destinations using `rapidfuzz` and updates the signage screen.
        *   `register_guest` (`/webhook/register-guest`): Saves new guest data in an in-memory dictionary.
        *   `check_person` (`/webhook/check-person`): Locates mentors or staff members.
        *   `show_event` (`/webhook/show-event`): Details specific sessions.
        *   `web_search` (`/webhook/web-search`): Fallback for external information requests.
        *   `current_schedule` (`/webhook/current-schedule`): Real-time event updates using the system clock.
*   **Personalization (`frontend/index.html`)**:
    *   A custom WebSocket connection (`ws = new WebSocket(signedUrl)`) is used.
    *   During the connection handshake, `conversation_initiation_client_data` is sent with a `dynamic_variables` payload containing `guest_name`, `visitor_type`, and `visitor_type_key`.
    *   If a guest name is injected, the system prompt uses conditional instructions:
        *   *New Guest (empty name)*: Greeting, name request, intake phase, and registration webhook trigger.
        *   *Returning Guest (name present)*: Friendly welcome back, intake bypass, and custom track recommendation.

---

### 2. Recommended Improvement Areas

#### A. Agent Behavior & Conversation Flow
1.  **Turn-Taking Eagerness**:
    *   *Mechanism*: Configure turn-taking latency and eagerness dynamically.
    *   *Improvement*: Currently, the default Normal eagerness might cause premature interruptions in noisy hackathon spaces or during spelling/intake. Adjusting this dynamically or setting it to **Patient** during intake (or when extracting name/email) ensures the user is not cut off, while reverting to **Eager** for short Q&A blocks ensures snappy feedback.
2.  **Voice Activity Detection (VAD) & Silence Timeout**:
    *   *Mechanism*: ElevenLabs allows tuning silence timeouts (1 to 30 seconds).
    *   *Improvement*: At a loud event like START Hack, noise filters are critical. Increase the speech-to-silence timeout threshold to prevent ambient noise or brief thinking pauses from triggering premature agent turns.
3.  **Soft Timeout & Filler Sounds**:
    *   *Mechanism*: ElevenLabs supports playing custom filler/background audio when LLM latency exceeds a threshold (`soft_timeout`).
    *   *Improvement*: We can configure custom filler sounds matching Laika's persona—such as a soft dog sniff, pant, or a quiet *"Hmm, da..."*—to fill the latency gap during database queries or complex webhook computations, rather than silence.

#### B. Knowledge Base Optimization
1.  **Modular Document Structuring**:
    *   *Mechanism*: ElevenLabs chunking works best on highly organized markdown.
    *   *Improvement*: Instead of compiling a single long knowledge file (`laika_kb.md`), split the KB into modular, smaller documents (e.g., `schedule.md`, `rules.md`, `sponsors.md`).
2.  **Semantic Headings & Metadata**:
    *   *Improvement*: Group schedules and wristband mappings under clear semantic headings (`#`, `##`, `###`) and explicitly add context markers (e.g. metadata tables) so ElevenLabs' internal chunker preserves structural alignment and avoids mixing unrelated days or track details.

#### C. Tool Integration Enhancements
1.  **Client-Side Tools Protocol**:
    *   *Mechanism*: Rather than executing server webhooks, register client-side tools directly inside the frontend code over the raw WebSocket channel.
    *   *Improvement*: ElevenLabs sends `type: "client_tool_call"` containing `tool_name`, `tool_call_id`, and `parameters`. The client executes the function locally (e.g., drawing on the canvas, changing map tabs, or vibrating) and responds with `type: "client_tool_result"`. This cuts out the FastAPI round-trip completely, reducing latency by **150ms–300ms** and eliminating local tunneling dependencies for interface updates.
2.  **Tool Call Processing Sounds**:
    *   *Mechanism*: Configured in the ElevenLabs tool dashboard.
    *   *Improvement*: Attach an interactive audio tag (like a digital click, typing sounds, or dog rustling) that plays automatically while the webhook is processing.
3.  **Dynamic Variable Assignment**:
    *   *Mechanism*: Map tool output fields to session variables.
    *   *Improvement*: Define path mappings on tool responses (e.g., mapping `found` or `room` fields from `check_person` response directly to custom session variables like `{{last_queried_room}}`). The agent can reference these in subsequent conversational turns without repeating logic.

#### D. Personalization & Contextual Awareness
1.  **System Variables Usage**:
    *   *Mechanism*: ElevenLabs provides built-in read-only system variables:
        *   `system__time`: The current time.
        *   `system__agent_turns`: Count of conversation turns.
        *   `system__conversation_history`: Active transcript history.
    *   *Improvement*: Reference `system__time` in the prompt instructions to give time-aware recommendations (e.g., if it is Saturday night, suggest checking out the VR simulator; if it is Sunday afternoon, remind them that the code freeze is coming up).
2.  **Client-Driven Contextual Updates**:
    *   *Mechanism*: Sending `type: "contextual_update"` messages from client to server.
    *   *Improvement*: When a user physically interacts with the signage screen (e.g., clicks a floor tab or views a sponsor detail), the frontend can send a contextual update:
        ```json
        {
          "type": "contextual_update",
          "text": "User clicked on Floor 4 Robotics area map"
        }
        ```
        This feeds the user's active UI actions directly into the agent's context without interrupting the current speech flow, enabling conversational responses like *"Ah, you are looking at Floor 4! That's where Gabriel runs the Robotics makerspace!"*
3.  **Persistent Returning Guest Identification**:
    *   *Improvement*: Read visitor name/type from the browser's local storage or leverage a facial check-in camera prior to connection initiation. Pass this data as `dynamic_variables` in the initiation payload. This immediately routes Laika into the **Returning Guest** flow on page load, providing an instantly personalized greeting.
