# LetsMeet — WebRTC Video Conferencing

[![CI](https://github.com/Kavya12G/LetsMeet-WebRTC/actions/workflows/ci.yml/badge.svg)](https://github.com/Kavya12G/LetsMeet-WebRTC/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-WebSockets-009688)
![WebRTC](https://img.shields.io/badge/WebRTC-peer--to--peer-orange)

A full-stack, Google Meet–style video conferencing app built with **FastAPI** and **WebRTC**. A FastAPI WebSocket server handles authentication, rooms, the waiting room and signaling; audio and video then flow directly between browsers.

**Live demo:** [letsmeet-webrtc-production.up.railway.app](https://letsmeet-webrtc-production.up.railway.app)

![LetsMeet meeting with chat](docs/screenshot.png)

---

## Architecture

```mermaid
flowchart LR
    subgraph Browsers
        A["Browser A"]
        B["Browser B"]
    end
    subgraph Server["FastAPI on Railway (Docker)"]
        REST["REST API<br/>/auth, /protected"]
        WS["WebSocket /ws<br/>rooms, waiting room,<br/>signaling, chat"]
    end
    DB[("PostgreSQL")]
    TURN["STUN / TURN"]

    A -- "HTTPS + JWT" --> REST
    B -- "HTTPS + JWT" --> REST
    A <-- "WSS" --> WS
    B <-- "WSS" --> WS
    REST --> DB
    A <-. "audio/video (SRTP, peer-to-peer)" .-> B
    A -.-> TURN
    B -.-> TURN
```

- **Control plane:** login, room membership, host admission, SDP offers/answers, ICE candidates, chat and presence all go through the FastAPI WebSocket.
- **Media plane:** audio and video never touch the server. Browsers connect peer-to-peer (mesh), with STUN/TURN for NAT traversal.

See [DOCUMENTATION.md](DOCUMENTATION.md) for the message protocol, flows and design decisions.

---

## Features

- Multi-user video/audio conferencing (peer-to-peer WebRTC)
- Real-time chat with WhatsApp-style bubbles
- Waiting room — host admits/denies participants
- Screen share with system audio
- Raise hand ✋ and emoji reactions 🎉
- Participant list with live mic/cam status
- Pin/spotlight any participant
- Noise suppression toggle
- Invite link with room pre-fill
- Meeting timer
- Connection quality indicator per tile
- Reconnection logic with exponential backoff
- Mobile responsive UI
- JWT auth with auto token refresh
- Recording of the whole meeting grid with mixed audio (saves locally as .webm)
- Built-in sign in / register with persistent sessions

---

## Tech Stack

- **Backend:** FastAPI, SQLAlchemy, PostgreSQL, Alembic
- **Auth:** JWT (access + refresh tokens), bcrypt, SlowAPI rate limiting
- **Real-time:** WebSocket signaling + WebRTC peer-to-peer
- **Frontend:** Vanilla HTML/CSS/JS (WebRTC, Web Audio, MediaRecorder APIs)
- **Testing / CI:** pytest (REST + WebSocket), GitHub Actions
- **Deployment:** Docker, Railway

---

## Local Setup

```bash
# 1. Clone the repo
git clone https://github.com/Kavya12G/LetsMeet-WebRTC.git
cd LetsMeet-WebRTC

# 2. Create virtual environment
python -m venv venv
venv\Scripts\activate      # Windows
source venv/bin/activate   # Mac/Linux

# 3. Install dependencies
pip install -r requirements.txt

# 4. Set up environment variables
cp .env.example .env
# Edit .env with your database credentials

# 5. Start PostgreSQL (or point DATABASE_URL at an existing Postgres)
docker compose --profile docker-db up -d db

# 6. Run migrations
alembic upgrade head

# 7. Start the server
uvicorn app.main:app --reload --port 8000
```

Open `http://localhost:8000`

---

## Testing Locally (Step-by-Step)

### Prerequisites
- Python 3.11+
- Docker Desktop (for PostgreSQL)
- A modern browser (Chrome recommended)

### 1. Start the app
Follow the Local Setup steps above. Once running, open `http://localhost:8000`.

### 2. Register / sign in
On the pre-join screen, choose **Register**, enter a username (3+ characters), email and password (8+ characters), and click **Create account**. You're signed in straight away. Next time, use **Sign in** with your email and password. Your session survives page reloads, and the access token is refreshed automatically before it expires.

### 3. Join a room
Enter a room name (or keep `room1`) and click **Join now**. The first person in a room becomes the host; everyone after that waits in the waiting room until the host admits them.

### 4. Test with multiple users
To simulate multiple participants, open the app in **two different browsers** (e.g. Chrome + Firefox) or use Chrome + an Incognito window. Register a second user and join the same room. (Two tabs in the same browser profile share the stored session, so sign out in the second tab first.)

### 5. Run the tests
```bash
pip install -r requirements-dev.txt
pytest -q
```
Tests use a temporary SQLite database, so they don't need PostgreSQL. They also run on every push via GitHub Actions (`.github/workflows/ci.yml`).

> **Note:** Camera/mic access requires HTTPS in production. On localhost, browsers allow it without HTTPS.

### 6. Test the invite link
Click the **🔗 Invite** button in the topbar — it copies a URL like `http://localhost:8000/?room=room1`. Open that URL in another browser tab to join the same room with the room pre-filled.

---

## Environment Variables

Copy `.env.example` to `.env` and fill in:

```
DATABASE_URL=postgresql://user:password@localhost:5432/dbname
SECRET_KEY=your-32-char-random-secret
ALGORITHM=HS256
ACCESS_TOKEN_EXPIRE_MINUTES=30
REFRESH_TOKEN_EXPIRE_MINUTES=10080
ALLOWED_ORIGINS=http://localhost:8000
TURN_URL=turn:openrelay.metered.ca:80
TURN_USERNAME=openrelayproject
TURN_CREDENTIAL=openrelayproject
```

---

## API

| Method | Endpoint | Description |
|---|---|---|
| POST | `/auth/register` | Register `{username, email, password}` |
| POST | `/auth/login` | Login `{email, password}` → access + refresh tokens |
| POST | `/auth/refresh` | Refresh tokens `{refresh_token}` |
| GET | `/protected/me` | Current user `{id, username, email}` (auth required) |
| GET | `/protected/ice-config` | TURN/STUN config (auth required) |
| WS | `/ws?token=JWT&room=ROOM` | WebSocket signaling |

Full API docs at `/docs` (Swagger UI).

---

## Deployment

Deployed on Railway with Docker. On every push to `main`:
1. Docker image is built
2. `alembic upgrade head` runs migrations
3. `uvicorn` starts the server

See [DOCUMENTATION.md](DOCUMENTATION.md) for full deployment guide and architecture details.

---

## Project Structure

```
app/
├── api/          # auth, protected, websocket endpoints
├── core/         # config, security, logging, rate limiter
├── db/           # database session and base
├── models/       # SQLAlchemy models
├── schemas/      # Pydantic schemas
├── services/     # business logic
└── templates/    # frontend (index.html)
alembic/          # database migrations
tests/            # pytest suite (auth + WebSocket signaling)
```

---

## License

MIT
