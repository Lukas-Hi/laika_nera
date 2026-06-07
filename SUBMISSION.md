# START HACK Vienna ’26 Team Submission

## 1. Track
**HOIV Robo Dog** (Home of Innovation Vienna + proximata)

## 2. Team Name
**HackHorizon**

## 3. Team Leader Name
**Jerom Palimattom Tom**

## 4. One-line pitch
AI-powered voice concierge that turns a doorbell ring into a hands-free welcome experience and updates 4K digital signage in under 150 ms.

## 5. GitHub Repo
https://github.com/jeromtom/laika

## 6. Tech stack
- **Voice AI & Speech**: ElevenLabs Conversational AI (Laika Agent, v3 expressive audio tags)
- **Backend Framework**: FastAPI (Python 3.11+), WebSockets for real-time signage push, `httpx` for outbound HTTP calls/webhooks, `rapidfuzz` for high-performance fuzzy matching
- **Digital Signage API**: Yodeck Digital Signage API (for remote TV display updates)
- **Robot Interface**: Unitree Go2 via Foxglove WebSocket bridge (`geometry_msgs/PoseStamped` goals)
- **Hardware stand-in**: Web-based phone IMU simulator (sending sensor data via WS to map movement) & MJPEG streaming proxy (`/dog/cam-stream` from DroidCam)
- **Deployment**: Cloudflare Tunnels (`cloudflared`) to expose local ports securely over public HTTPS endpoints

## 7. Demo Video (Max 3 Min)
[Insert Demo Video Link here (e.g., YouTube/Loom/Vimeo)]

## 8. Problem you solved
HOIV lacks a traditional help desk but hosts a constant flow of investors, founders, and events. We solved the friction of welcoming and guiding guests under tight latency limits. Our system captures speech, matches the visitor's intent against HOIV's live directory of rooms/people/events, and displays the destination map instantly (total ring-to-display loop in under 500 ms) while greeting the guest naturally.

## 9. Live demo link
- Public Doorbell View: https://laika.jeromtom.com/static/index.html?view=doorbell
- Public Dual View: https://laika.jeromtom.com/static/index.html?view=dual
- Public Signage View: https://laika.jeromtom.com/static/index.html?view=signage

## 10. ElevenLabs Best Project Award Consideration
- **Conversational AI Agent**: Employs a warm Russian-accented dog persona named Laika, utilizing expressive v3 audio tags to make greetings friendly and natural.
- **Server Tools (Webhooks)**: Integrated 4 key backend webhooks (`navigate_to`, `register_guest`, `check_person`, `show_event`) mapped to FastAPI for live data retrieval and screen updates.
- **Knowledge Base Sync**: Built `backend/sync_agent.py` to synchronize system prompts and local markdown files (`laika_kb.md`) to the agent via ElevenLabs API, ensuring event and location details are always in sync.
- **Impact**: ElevenLabs serves as the main voice interaction brain, understanding intent instantly and driving our sub-150 ms physical signage update loop.

## 11. Notes for judges
- We implemented a complete ROS 2 navigation integration in `backend/go2_client.py` for the Unitree Go2.
- Since direct robot access was limited during the hackathon, we built a phone-as-dog stand-in mode: mounting a phone to a stand-in, using its IMU sensors streamed over WebSockets to move a dot on the 4D Canvas map, and proxying its camera stream via `/dog/cam-stream` with a custom Busy Takeover overlay.
- All code is fully tested with unit tests (`pytest`).
