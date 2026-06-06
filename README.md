# Laika — HOIV Vienna Voice Concierge

Browser-based voice concierge powered by ElevenLabs Conversational AI.  
Guides HOIV visitors to their destinations, updates YoDeck signage, and queues Go2 robot navigation goals.

## Quick Start

### 1. Install
```bash
pip install -r requirements.txt
```

### 2. Configure
```bash
cp .env.example .env
# Fill in ELEVENLABS_API_KEY, ELEVENLABS_AGENT_ID, YODECK_API_KEY, YODECK_SCREEN_ID
```

### 3. Expose the backend (required for ElevenLabs webhook)
```bash
ngrok http 8000
```

### 4. Configure the ElevenLabs agent
- Create agent at https://elevenlabs.io/app/conversational-ai
- Paste the prompt from `backend/agent_prompt.py`
- Add server tool `navigate_to` → POST `https://<ngrok-url>/webhook/navigate`
- Parameter: `destination_query` (string)
- Copy the Agent ID into `.env`

### 5. Run
```bash
uvicorn backend.main:app --reload --port 8000
```
Open `frontend/index.html` in Chrome. Click 🔔 and speak.

## Architecture

```
Browser → ElevenLabs WebSocket (audio) → navigate_to webhook → FastAPI
                                                                    ├── fuzzy match (hoiv_directory.json)
                                                                    ├── YoDeck screen update
                                                                    └── Go2 Foxglove WS goal
```

## Tests
```bash
pytest -v
```

## Go2 Integration
Set `GO2_WS_URL=ws://<robot-ip>:8765` when on the robot's WiFi.  
The navigation goal uses the Foxglove WebSocket bridge with CDR-encoded `geometry_msgs/PoseStamped`.

## YoDeck Note
Verify the exact API endpoint and payload shape from https://app.yodeck.com/api-docs/#tag/Screens  
with your credentials. The `PATCH /screen/{id}/` implementation in `backend/yodeck.py` may need  
adjustment depending on how YoDeck exposes screen content updates.
