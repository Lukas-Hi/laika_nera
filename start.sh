#!/bin/bash

echo "Starting Cloudflare Tunnel (laika → laika.jeromtom.com)..."
cloudflared tunnel run laika &
CF_PID=$!

echo "Syncing system prompt to ElevenLabs agent..."
python -m backend.sync_agent || echo "  (sync failed — continuing with stale remote prompt)"

echo "Starting Laika backend on :8000..."
uvicorn backend.main:app --host 0.0.0.0 --port 8000

# When uvicorn exits (Ctrl+C), kill cloudflared too
kill $CF_PID 2>/dev/null || true
