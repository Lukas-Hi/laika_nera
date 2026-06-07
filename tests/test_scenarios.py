import httpx
import json

BASE_URL = "http://localhost:8000"

def call_webhook(endpoint, payload=None):
    url = f"{BASE_URL}{endpoint}"
    print(f"\n--- Testing POST {endpoint} ---")
    if payload:
        print(f"Payload: {json.dumps(payload, indent=2)}")
        resp = httpx.post(url, json=payload, timeout=10.0)
    else:
        resp = httpx.post(url, timeout=10.0)
    print(f"Status: {resp.status_code}")
    print(f"Response: {json.dumps(resp.json(), indent=2)}")

def main():
    # 1. Navigation query for "Robotics Club" (Makerspace)
    call_webhook("/webhook/navigate", {"destination_query": "Robotics Club"})
    
    # 2. Register Guest
    call_webhook("/webhook/register-guest", {"guest_name": "Jerome", "visitor_type": "startup"})
    
    # 3. Check Person
    call_webhook("/webhook/check-person", {"person_name": "Vlad Petrea"})
    
    # 4. Show Event
    call_webhook("/webhook/show-event", {"event_query": "Opening Ceremony"})
    
    # 5. Show Image (schedule)
    call_webhook("/webhook/show-image", {"image_key": "schedule_day2"})
    
    # 6. Current Schedule
    call_webhook("/webhook/current-schedule")

if __name__ == "__main__":
    main()
