# HOIV Venue Layout — START Hack Vienna '26
> Source: OpenStreetMap Way 31869552 + HOIV Physical Site Layout + START Hack Track Map  
> **Building Footprint: ~46.5 m (N-S long axis) × ~12.6 m (E-W short axis)**  
> Aspect ratio: **3.70:1** (nearly 4× longer than wide)  

---

## 📐 Real-World Dimensions & Scaling
The digital twin coordinates are mapped to a landscape aspect ratio layout representing the HOIV building rotated by 90 degrees (North on the LEFT, South on the RIGHT).

```
ViewBox: 0 0 740 200 (landscape representation)
Scale Factor: ~15.9 pixels/meter (1 SVG unit ≈ 6.3 cm)
Midpoint Corridor: y = 100 (horizontal centerline running left to right)
Elevator/Stairs Core: x = 310 to 430
```

---

## 🏢 Room Blueprint Specifications (740×200 grid)

### Floor 0 — Ground Floor
| Room ID | Room Name | Center X (`cx`) | Center Y (`cy`) | Width (`w`) | Height (`h`) | Type | Track | Description / Notes |
|---------|-----------|-----------------|-----------------|-------------|--------------|------|-------|---------------------|
| `0f-lobby` | Lobby & Reception | 370 | 100 | 120 | 196 | `entrance` | — | Main entry point with reception and core stairs/elevator. |
| `0f-toilet` | Toilet | 65 | 48 | 118 | 88 | `amenity` | — | Left wing, north face. First door on the left from lobby. |
| `0f-volunteer` | Volunteer Room | 195 | 48 | 118 | 88 | `staff` | — | Left wing, north face. Staff coordination. |
| `0f-mentor` | Mentor Room | 65 | 152 | 118 | 88 | `meeting` | `hoiv` | Left wing, south face. Mentor matching space. |
| `0f-kitchen` | Kitchen | 195 | 152 | 118 | 88 | `amenity` | — | Left wing, south face. Snacks and drinks. |
| `0f-event-hall` | Event Hall | 155 | 100 | 300 | 196 | `event` | `fonio` | Fonio.ai track space. Spans full left corridor. |
| `0f-hacker-1` | Hacker Room 1 | 490 | 48 | 100 | 88 | `workspace` | — | Right wing, north face. |
| `0f-hacker-2` | Hacker Room 2 | 600 | 48 | 100 | 88 | `workspace` | — | Right wing, north face. |
| `0f-hacker-3` | Hacker Room 3 | 700 | 48 | 72 | 88 | `workspace` | — | Right wing, north face (corner). |
| `0f-priv-office` | Private Office | 490 | 152 | 100 | 88 | `office` | — | Right wing, south face. |
| `0f-bmz` | BMZ Electrical | 600 | 152 | 100 | 88 | `utility` | — | Right wing, south face. Restricted access. |
| `0f-no-entry` | No Entry | 700 | 152 | 72 | 88 | `restricted` | — | Right wing, south face. Staff only. |
| `0f-large-hack` | Large Hacker Room | 680 | 100 | 110 | 196 | `workspace` | — | Right wing, full height. |

### Floor 1 — Artist Residencies & VR/AR Labs
| Room ID | Room Name | Center X (`cx`) | Center Y (`cy`) | Width (`w`) | Height (`h`) | Type | Track | Description / Notes |
|---------|-----------|-----------------|-----------------|-------------|--------------|------|-------|---------------------|
| `1f-elevator` | Elevator / Stairs | 370 | 100 | 120 | 140 | `elevator` | — | Elevator/Stairs core. |
| `1f-3d-scan` | 3D Scanning Lab | 490 | 48 | 120 | 88 | `studio` | — | Front of elevator, south wing. |
| `1f-vrei` | VREI | 630 | 48 | 180 | 88 | `studio` | `proximata` | Proximata track space. South wing, north face. |
| `1f-coworking` | Creative CoWorking | 155 | 100 | 300 | 196 | `workspace` | — | Open artist residency space. Left of elevator. |
| `1f-toilet` | Toilet | 490 | 152 | 120 | 88 | `amenity` | — | Right of elevator, south face. |
| `1f-vr-lab` | AR/VR Lab | 640 | 152 | 180 | 88 | `studio` | `proximata` | Proximata track space. Right of elevator, south face. |

### Floor 2 — Offices & Wellness
| Room ID | Room Name | Center X (`cx`) | Center Y (`cy`) | Width (`w`) | Height (`h`) | Type | Track | Description / Notes |
|---------|-----------|-----------------|-----------------|-------------|--------------|------|-------|---------------------|
| `2f-elevator` | Elevator / Stairs | 370 | 100 | 120 | 140 | `elevator` | — | Elevator/Stairs core. |
| `2f-physio` | Physiotherapy | 550 | 48 | 320 | 88 | `amenity` | — | Front of elevator. |
| `2f-nap` | Nap Room | 130 | 48 | 240 | 88 | `amenity` | — | Left of elevator, north face. sleep/rest pods. |
| `2f-euro-finance` | Euro Finance AG | 130 | 152 | 240 | 88 | `office` | — | Left of elevator, south face. |
| `2f-innovation` | HOIV Innovation Desk | 590 | 152 | 240 | 88 | `workspace` | — | Right of elevator, south corridor. |
| `2f-studio` | Private Studio | 700 | 48 | 72 | 88 | `office` | — | Right of elevator, north face. |

### Floor 4 — Main Hackathon Hub ⭐
| Room ID | Room Name | Center X (`cx`) | Center Y (`cy`) | Width (`w`) | Height (`h`) | Type | Track | Description / Notes |
|---------|-----------|-----------------|-----------------|-------------|--------------|------|-------|---------------------|
| `4f-elevator` | Elevator / Stairs | 370 | 100 | 120 | 140 | `elevator` | — | Elevator/Stairs core. |
| `4f-chill` | Chill Zone | 550 | 48 | 320 | 88 | `social` | — | Chill & beverage center. Front of elevator. |
| `4f-portfolio` | HOIV Portfolio Cos | 130 | 48 | 240 | 88 | `office` | — | Left of elevator, north face. |
| `4f-robotics` | TU Wien Robotics Lab | 130 | 152 | 240 | 88 | `workspace` | `hoiv` | HOIV track challenge & Go2 dog charging dock. |
| `4f-toilet` | Toilet | 490 | 48 | 80 | 55 | `amenity` | — | Right of elevator, north face. |
| `4f-kitchen` | Kitchen | 490 | 105 | 80 | 55 | `amenity` | — | Right of elevator, mid. |
| `4f-hackerspace` | Large Hackerspace | 490 | 165 | 80 | 55 | `workspace` | — | Main hacker working zone. Right of elevator, bottom. |
| `4f-3d-lab` | 3D Lab | 590 | 48 | 100 | 88 | `studio` | — | Right corridor, top. |
| `4f-techvoid` | TechVoid Room | 610 | 152 | 140 | 55 | `workspace` | `techbold` | Techbold track challenge room. |
| `4f-notarity` | Notarity Room | 680 | 48 | 100 | 55 | `meeting` | `notarity` | Notarity track challenge room. |
| `4f-folio-ai` | Folio.ai Room | 720 | 152 | 60 | 88 | `meeting` | `proximata` | Proximata Smart Glasses track challenge room. |

---

## 🛠️ Instructions for Updating the Map Layout
If rooms are moved or resized by the HOIV team:
1. Update coordinates (`cx`, `cy`, `w`, `h`) in `/frontend/index.html` inside the `hoivRooms` array.
2. Ensure the center coordinates `cx` and `cy` place the room correctly relative to the horizontal corridor (`cy = 100`).
3. If adding a new track, update the `TRACK_COLORS` object at the top of the frontend file.
4. Keep the aspect ratio aligned with `740×200` to prevent visual deformation.
