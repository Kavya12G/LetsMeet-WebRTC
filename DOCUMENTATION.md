# LetsMeet-WebRTC — Project Documentation

## Overview

A full-stack real-time video conferencing application built with FastAPI (Python) and WebRTC. Supports multi-user video/audio calls, chat, screen sharing, room access control, and more. Deployed on Railway with PostgreSQL.

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | FastAPI (Python 3.11) |
| Database | PostgreSQL + SQLAlchemy ORM |
| Migrations | Alembic |
| Auth | JWT (access + refresh tokens) |
| Real-time | WebSocket (FastAPI) + WebRTC (peer-to-peer) |
| Frontend | Vanilla HTML/CSS/JS (single template) |
| Deployment | Railway (Docker) |
| Rate limiting | SlowAPI |

---

## Project Structure

```
├── app/
│   ├── api/
│   │   ├── auth.py          # Register, login, refresh token endpoints
│   │   ├── protected.py     # /me endpoint, /ice-config (TURN credentials)
│   │   └── ws.py            # WebSocket signaling server
│   ├── core/
│   │   ├── config.py        # Settings from .env (pydantic-settings)
│   │   ├── connection_manager.py  # WebSocket connection registry
│   │   ├── dependencies.py  # get_current_user dependency
│   │   ├── limiter.py       # SlowAPI rate limiter instance
│   │   ├── logging.py       # Logging setup
│   │   └── security.py      # Password hashing, JWT creation/decode
│   ├── db/
│   │   ├── base.py          # SQLAlchemy Base
│   │   └── session.py       # Engine, SessionLocal, get_db
│   ├── models/
│   │   └── user.py          # User DB model
│   ├── schemas/
│   │   ├── token_schema.py  # Token response schema
│   │   └── user_schema.py   # UserCreate, UserResponse schemas
│   ├── services/
│   │   └── auth_service.py  # create_user, authenticate_user
│   ├── templates/
│   │   └── index.html       # Entire frontend (single file)
│   └── main.py              # FastAPI app entry point
├── alembic/                 # Database migrations
│   ├── env.py
│   ├── script.py.mako
│   └── versions/            # Migration files
├── tests/                   # pytest: auth + WebSocket signaling (SQLite, no Postgres needed)
├── .github/workflows/ci.yml # Runs pytest on every push / PR
├── requirements-dev.txt     # requirements.txt + pytest, httpx
├── pytest.ini
├── alembic.ini
├── Dockerfile
├── docker-compose.yml       # Local dev (app + postgres)
├── railway.toml             # Railway deployment config
├── requirements.txt
├── start.sh                 # Container startup script
├── .env                     # Local environment variables (never commit)
├── .env.example             # Template for environment variables
├── .gitignore
└── .dockerignore
```

---

## Environment Variables

| Variable | Description | Example |
|---|---|---|
| `DATABASE_URL` | PostgreSQL connection string | `postgresql://user:pass@host:5432/db` |
| `SECRET_KEY` | JWT signing key (32+ random chars) | `a3f8...` |
| `ALGORITHM` | JWT algorithm | `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access token lifetime | `30` |
| `REFRESH_TOKEN_EXPIRE_MINUTES` | Refresh token lifetime | `10080` (7 days) |
| `ALLOWED_ORIGINS` | CORS allowed origins (comma-separated) | `https://letsmeet-webrtc-production.up.railway.app` |
| `TURN_URL` | TURN server URL | `turn:openrelay.metered.ca:80` |
| `TURN_USERNAME` | TURN server username | `openrelayproject` |
| `TURN_CREDENTIAL` | TURN server password | `openrelayproject` |

---

## API Endpoints

### Auth
| Method | Path | Description |
|---|---|---|
| POST | `/auth/register` | Register new user `{username, email, password}` |
| POST | `/auth/login` | Login `{email, password}` → returns access + refresh tokens |
| POST | `/auth/refresh` | Refresh tokens `{refresh_token}` → returns new token pair |

### Protected
| Method | Path | Description |
|---|---|---|
| GET | `/protected/me` | Returns current user `{id, username, email}` |
| GET | `/protected/ice-config` | Returns TURN/STUN ICE config (auth required) |

### WebSocket
| Path | Description |
|---|---|
| `WS /ws?token=JWT&room=ROOM_ID` | Main signaling WebSocket |

### Other
| Method | Path | Description |
|---|---|---|
| GET | `/` | Serves the frontend HTML |
| GET | `/docs` | Swagger UI |

---

## Features

### 1. JWT Authentication
- Sign in / register form on the pre-join screen (no more copying tokens from Swagger)
- Register with `username`, `email`, `password` (min 8 chars); login with `email` + `password`
- Login returns `access_token` (30 min) and `refresh_token` (7 days), each with a `type` claim
- The server only accepts the right token type in each place: access tokens for `/protected/*` and the WebSocket, refresh tokens for `/auth/refresh`
- Tokens are stored in `localStorage`, so a reload keeps you signed in
- Frontend auto-refreshes the access token 2 minutes before expiry, and refreshes before reconnecting if it has already expired
- Rate limited: 10 requests/minute on register and login

### 2. WebRTC Video Conferencing
- Peer-to-peer video/audio using browser WebRTC APIs
- Works well up to 4-6 participants (beyond that needs SFU)
- ICE config fetched from server — TURN credentials never exposed in frontend
- STUN fallback if TURN fetch fails
- Uses `wss://` on HTTPS automatically

### 3. WebSocket Signaling
- Handles: `offer`, `answer`, `ice_candidate`, `existing_users`, `new_user`, `user_left`
- `offer` / `answer` / `ice_candidate` are only relayed to a `target` in the sender's own room
- Broadcast messages (`chat`, `media_state`, `raise_hand`, `reaction`) are rebuilt with known fields only, not forwarded as-is
- Malformed JSON is ignored instead of crashing the connection
- Same account connecting again (second tab/device): the older socket is closed with code `4001` and the new one takes over the seat
- Existing users send offers to new joiners (not the other way)
- All user IDs normalized to strings to prevent int/string mismatch bugs
- `ontrack` uses `new MediaStream()` + `addTrack()` — avoids `e.streams[0]` unreliability

### 4. Room Management
- Rooms are identified by string ID (e.g. `room1`)
- In-memory state: `rooms`, `room_hosts`, `user_names`, `user_rooms`
- First user to join becomes host automatically

### 5. Reconnection Logic
- 8-second grace period on disconnect — user not removed immediately
- If user reconnects within 8s: peers get `peer_reconnected`, re-negotiate
- If not: `user_left` sent to all peers, cleanup runs
- Frontend: exponential backoff retry (1s → 2s → 4s → 8s → 16s max)
- Reconnect overlay shown during retries
- Only triggers after a successful first join (`_hasJoinedOnce` flag)

### 6. Room Access Control (Waiting Room)
- First user → instant host, no waiting
- Subsequent users → sent to waiting room, host sees admit/deny popup
- Only the current host can admit or deny (checked on the server)
- Host admits → user joins immediately (the waiter's coroutine wakes on an `asyncio.Event`)
- Host denies → user gets rejection message
- Auto-denied after 60 seconds if host doesn't respond
- If the waiting user cancels or disconnects, the host's admit card is removed (`admission_cancelled`)
- If host leaves → next user in room becomes host and receives any pending admission requests

### 7. Chat
- WhatsApp-style bubbles: current user right (green), others left (dark)
- Sender name shown above each message
- Timestamp below each message
- Messages broadcast to all room participants via WebSocket

### 8. Pre-join Screen
- Camera preview before joining
- Mic/camera toggle before joining
- State (muted/cam off) carries over to meeting controls
- Room pre-filled from URL param `?room=ROOM_ID`

### 9. Video Grid Layout
- Google Meet-style grid that fills the viewport
- Auto-adjusts columns/rows based on participant count
- Each tile shows: video, avatar (initial letter when cam off), username label
- Speaking indicator (green outline) via Web Audio API

### 10. Mute/Camera State on Tiles
- 🔇 icon shown on tile when participant is muted
- Avatar shown when camera is off
- State broadcast via `media_state` WebSocket message
- Initial state broadcast on join

### 11. Participant List Panel
- Toggle with 👥 button in controls
- Shows all participants with avatar initial, name, mic/cam status icons
- Live updates when anyone joins, leaves, mutes, or toggles camera
- Shows participant count in header

### 12. Pin / Spotlight
- Click 📌 on any tile to pin it (fills entire grid)
- All other tiles hidden while pinned
- Click again to unpin and restore grid
- Auto-unpins if pinned participant leaves

### 13. Noise Suppression
- Enabled by default (`noiseSuppression`, `echoCancellation`, `autoGainControl`)
- 🔉 button toggles on/off (turns red when off)
- Re-acquires audio track with new constraints
- Hot-swaps track in all peer connections via `replaceTrack` — no call drop
- Mute state preserved across toggle

### 14. Invite Link
- 🔗 Invite button in topbar copies shareable URL
- URL format: `https://letsmeet-webrtc-production.up.railway.app/?room=room1`
- Opening the link pre-fills the room field automatically
- Falls back to `prompt()` dialog if clipboard API unavailable

### 15. Screen Share
- 🖥 button requests screen capture
- Requests system audio alongside video (`audio: true` in `getDisplayMedia`)
- Replaces both video and audio tracks in all peer connections
- Local tile label changes to "Name (screen)"
- Automatically switches back to camera when screen share ends
- System audio requires user to check "Share system audio" in browser dialog

### 16. Raise Hand
- ✋ button toggles hand raised state
- Bouncing hand icon appears on your tile for all participants
- Button turns yellow when hand is raised
- Broadcast via `raise_hand` WebSocket message

### 17. Emoji Reactions
- 😊 button opens emoji picker (👍 🎉 ❤️ 😂 👏 🔥)
- Clicking an emoji sends floating animation from your tile
- All participants see the reaction float up and fade out
- Broadcast via `reaction` WebSocket message

### 18. Connection Quality Indicator
- Colored dot on each remote tile (top-right corner)
- 🟢 Good: RTT < 150ms, packet loss < 2%
- 🟡 Fair: RTT < 400ms, packet loss < 8%
- 🔴 Poor: RTT > 400ms or packet loss > 8%
- Hover to see exact RTT in ms
- Updates every 3 seconds via `RTCPeerConnection.getStats()`

### 19. Meeting Timer
- Shows elapsed time in topbar (`MM:SS`, switches to `HH:MM:SS` after 1 hour)
- Starts when you successfully join a room
- Stops and resets when you leave

### 20. Recording
- ⏺ starts recording (button turns red), ⏹ stops and downloads
- `MediaRecorder` only records one video and one audio track, so visible tiles are drawn onto a 1280×720 `<canvas>` (30 fps), and every participant's audio is mixed with the Web Audio API
- People who join mid-recording are picked up automatically
- Saves as `letsmeet-<timestamp>.webm` to the user's machine; leaving the room stops and saves the recording
- The canvas is only redrawn about once a second while the tab is in the background (browser timer throttling)

### 21. Mobile Responsive UI
- Viewport meta tag for proper mobile scaling
- Topbar compresses on small screens
- Chat panel hidden by default on mobile, slides up from bottom via 💬 button
- Controls bar spans full width at bottom on mobile
- Participant panel opens as top drawer on mobile
- Pre-join screen goes full screen on mobile

---

## Database Schema

### users table
| Column | Type | Description |
|---|---|---|
| id | Integer (PK) | Auto-increment |
| username | String | Unique, min 3 chars |
| email | String | Unique |
| hashed_password | String | bcrypt hash |

---

## Security

- Passwords hashed with bcrypt (passlib)
- JWT signed with `SECRET_KEY` — change from default in production
- Token `type` claim enforced: refresh tokens can't open the WebSocket or call protected routes
- Rate limiting on auth endpoints (10 req/min register/login, 20 req/min refresh), keyed on the real client IP (Uvicorn `--proxy-headers` behind Railway's proxy)
- CORS locked to `ALLOWED_ORIGINS`; credentials are only allowed when origins are explicit (never with `*`)
- TURN credentials served server-side only — never in frontend code
- Host-only admit/deny, room-scoped signaling relay
- User-supplied text (usernames, chat) rendered with `textContent`, never `innerHTML`
- No unauthenticated WebSocket endpoints (the old `/ws/signal/...` router was removed)
- Password minimum 8 characters, username minimum 3 characters

---

## Deployment (Railway)

### Initial Setup
1. Push code to GitHub (`.env` is gitignored)
2. Create Railway project → Deploy from GitHub repo
3. Add PostgreSQL plugin inside the same project
4. Set environment variables (copy from `.env.example`)
5. Railway auto-deploys on every push to `main`

### On Every Deploy
The Dockerfile runs:
```
alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT --ws websockets --timeout-keep-alive 75 --proxy-headers --forwarded-allow-ips='*'
```
Migrations run first, then the server starts. `--proxy-headers` makes Uvicorn take the client IP from Railway's `X-Forwarded-For` header, so rate limits apply per user instead of to the proxy's IP. Trusting all forwarders (`*`) is fine here because the container is only reachable through Railway's proxy.

### Adding a Database Migration
When you change a model:
```bash
alembic revision --autogenerate -m "describe your change"
git add alembic/versions/
git commit -m "migration: describe your change"
git push
```

---

## Local Development

```bash
# 1. Create and activate virtual environment
python -m venv venv
venv\Scripts\activate  # Windows
source venv/bin/activate  # Mac/Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Start PostgreSQL (via Docker)
docker compose --profile docker-db up -d db

# 4. Run migrations
alembic upgrade head

# 5. Start the server
uvicorn app.main:app --reload --port 8000
```

Open `http://localhost:8000`

---

## Known Limitations

- In-memory room state — lost on server restart (fix: Redis)
- Peer-to-peer WebRTC — degrades beyond 6 participants (fix: SFU like LiveKit)
- Single server instance — horizontal scaling requires Redis pub/sub for WebSocket routing
- Recording saves locally — no server-side storage
- Refresh tokens are not rotated or revocable (no server-side token store); a stolen refresh token is valid for 7 days
- Tokens in `localStorage` are readable by any script on the page, so XSS prevention matters

---

## Future Improvements

| Feature | Complexity | Notes |
|---|---|---|
| Redis for shared state | Medium | Survives restarts, enables multi-instance |
| SFU (LiveKit/mediasoup) | High | Required for 10+ participants |
| Room passwords | Low | Add password field to room creation |
| Server-side recording | Medium | Requires file storage (S3 or Railway volumes) |
| Refresh token rotation + logout | Medium | Store token IDs in DB/Redis, revoke on use/logout |
| Breakout rooms | High | Sub-rooms within a main room |
| Virtual background/blur | High | Requires MediaPipe selfie segmentation |
| Push notifications | Medium | Notify when someone joins your room |
