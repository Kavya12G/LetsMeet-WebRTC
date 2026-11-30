from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from app.db.session import SessionLocal
from app.core.security import decode_token
from app.models.user import User
from app.core.connection_manager import ConnectionManager
from app.core.logging import logger
import json
import asyncio

router = APIRouter()
manager = ConnectionManager()

rooms: dict[str, set[int]] = {}      # room_id -> set(user_ids)
room_hosts: dict[str, int] = {}      # room_id -> host user_id
user_names: dict[int, str] = {}      # user_id -> username
user_rooms: dict[int, str] = {}      # user_id -> room_id
pending_removal: dict[int, asyncio.Task] = {}

# room_id -> {user_id -> {"event": asyncio.Event, "admitted": bool}}
waiting: dict[str, dict] = {}

GRACE_SECONDS = 8
ADMIT_TIMEOUT = 60

# Messages relayed peer-to-peer to a single `target` in the same room.
SIGNAL_TYPES = {"offer", "answer", "ice_candidate"}


def _as_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _load_username(user_id: int):
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        return user.username if user else None
    finally:
        db.close()


async def _broadcast(room_id: str, sender_id: int, message: dict):
    for peer_id in list(rooms.get(room_id, ())):
        if peer_id != sender_id:
            await manager.send_to_user(peer_id, message)


async def _remove_from_room(user_id: int, room_id: str):
    if user_rooms.get(user_id) == room_id:
        user_rooms.pop(user_id, None)
    if str(user_id) not in manager.active_connections:
        user_names.pop(user_id, None)
    if room_id not in rooms:
        return
    rooms[room_id].discard(user_id)
    if room_hosts.get(room_id) == user_id:
        remaining = list(rooms[room_id])
        if remaining:
            new_host = remaining[0]
            room_hosts[room_id] = new_host
            await manager.send_to_user(new_host, {"type": "you_are_host"})
            for waiting_id in list(waiting.get(room_id, {})):
                await manager.send_to_user(new_host, {
                    "type": "admission_request", "user_id": waiting_id,
                    "username": user_names.get(waiting_id, str(waiting_id))
                })
        else:
            room_hosts.pop(room_id, None)
    if not rooms[room_id]:
        rooms.pop(room_id, None)
        return
    await _broadcast(room_id, user_id, {"type": "user_left", "user_id": user_id})


async def _remove_after_grace(user_id: int, room_id: str):
    await asyncio.sleep(GRACE_SECONDS)
    pending_removal.pop(user_id, None)
    await _remove_from_room(user_id, room_id)


async def _await_admission(websocket: WebSocket, entry: dict) -> str:
    """Wait for the host's decision while still reading the joiner's socket.

    Returns "decided", "cancelled" (joiner sent cancel_wait) or "closed".
    """
    decision = asyncio.create_task(entry["event"].wait())
    recv = None
    try:
        while True:
            recv = asyncio.create_task(websocket.receive_text())
            done, _ = await asyncio.wait({recv, decision}, return_when=asyncio.FIRST_COMPLETED)
            if decision in done:
                return "decided"
            try:
                msg = json.loads(recv.result())
            except ValueError:
                continue
            except Exception:
                return "closed"
            if isinstance(msg, dict) and msg.get("type") == "cancel_wait":
                return "cancelled"
    finally:
        decision.cancel()
        if recv is not None and not recv.done():
            recv.cancel()


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    token = websocket.query_params.get("token")
    room_id = websocket.query_params.get("room")

    if not token or not room_id:
        await websocket.close(code=1008)
        return

    payload = decode_token(token, expected_type="access")
    user_id = _as_int(payload.get("sub")) if payload else None
    if user_id is None:
        await websocket.close(code=1008)
        return

    username = await run_in_threadpool(_load_username, user_id)
    if not username:
        await websocket.close(code=1008)
        return

    await websocket.accept()
    await manager.connect(user_id, websocket)

    task = pending_removal.pop(user_id, None)
    if task:
        task.cancel()
    previous_room = user_rooms.get(user_id)
    if previous_room and previous_room != room_id:
        await _remove_from_room(user_id, previous_room)

    user_names[user_id] = username
    rooms.setdefault(room_id, set())

    # ── Reconnect (back within the grace period, or the same user from a new tab) ──
    if user_id in rooms[room_id]:
        await _broadcast(room_id, user_id, {
            "type": "peer_reconnected", "user_id": user_id, "username": username
        })
        existing = [uid for uid in rooms[room_id] if uid != user_id]
        await manager.send_to_user(user_id, {
            "type": "existing_users",
            "users": existing,
            "user_names": {str(uid): user_names.get(uid, str(uid)) for uid in existing},
            "my_id": user_id, "my_name": username,
            "is_reconnect": True, "is_host": room_hosts.get(room_id) == user_id
        })

    # ── First user → host, instant join ──
    elif not rooms[room_id]:
        rooms[room_id].add(user_id)
        user_rooms[user_id] = room_id
        room_hosts[room_id] = user_id
        await manager.send_to_user(user_id, {
            "type": "existing_users",
            "users": [], "user_names": {},
            "my_id": user_id, "my_name": username,
            "is_reconnect": False, "is_host": True
        })

    # ── Waiting room ──
    else:
        host_id = room_hosts.get(room_id)
        await manager.send_to_user(user_id, {
            "type": "waiting_admission", "my_id": user_id, "my_name": username
        })
        if host_id:
            await manager.send_to_user(host_id, {
                "type": "admission_request", "user_id": user_id, "username": username
            })

        entry = {"event": asyncio.Event(), "admitted": False}
        waiting.setdefault(room_id, {})[user_id] = entry

        try:
            outcome = await asyncio.wait_for(_await_admission(websocket, entry), timeout=ADMIT_TIMEOUT)
        except asyncio.TimeoutError:
            outcome = "timeout"

        waiting.get(room_id, {}).pop(user_id, None)

        if outcome != "decided":
            host_id = room_hosts.get(room_id)
            if host_id:
                await manager.send_to_user(host_id, {"type": "admission_cancelled", "user_id": user_id})

        if outcome == "closed":
            manager.disconnect(user_id, websocket)
            return

        if not entry["admitted"]:
            await manager.send_to_user(user_id, {"type": "admission_denied"})
            manager.disconnect(user_id, websocket)
            return

        # Admitted — full join
        existing = [uid for uid in rooms.get(room_id, ())]
        await manager.send_to_user(user_id, {
            "type": "existing_users",
            "users": existing,
            "user_names": {str(uid): user_names.get(uid, str(uid)) for uid in existing},
            "my_id": user_id, "my_name": username,
            "is_reconnect": False, "is_host": False
        })
        rooms.setdefault(room_id, set()).add(user_id)
        user_rooms[user_id] = room_id
        room_hosts.setdefault(room_id, user_id)
        await _broadcast(room_id, user_id, {
            "type": "new_user", "user_id": user_id, "username": username
        })

    # ── Message loop ──
    try:
        while True:
            data = await websocket.receive_text()
            try:
                message = json.loads(data)
            except ValueError:
                continue
            if not isinstance(message, dict):
                continue
            signal_type = message.get("type")

            if signal_type in ("admit_user", "deny_user"):
                if room_hosts.get(room_id) != user_id:
                    logger.warning(f"User {user_id} tried to {signal_type} in room {room_id} without being host")
                    continue
                entry = waiting.get(room_id, {}).get(_as_int(message.get("user_id")))
                if entry:
                    entry["admitted"] = signal_type == "admit_user"
                    entry["event"].set()
                continue

            if signal_type == "chat":
                await _broadcast(room_id, user_id, {
                    "type": "chat", "from": user_id,
                    "from_name": username, "message": message.get("message")
                })
                continue

            if signal_type == "media_state":
                await _broadcast(room_id, user_id, {
                    "type": "media_state", "from": user_id,
                    "audio_muted": message.get("audio_muted"),
                    "video_off": message.get("video_off")
                })
                continue

            if signal_type == "raise_hand":
                await _broadcast(room_id, user_id, {
                    "type": "raise_hand", "from": user_id, "raised": bool(message.get("raised"))
                })
                continue

            if signal_type == "reaction":
                await _broadcast(room_id, user_id, {
                    "type": "reaction", "from": user_id, "emoji": message.get("emoji")
                })
                continue

            if signal_type in SIGNAL_TYPES:
                target = _as_int(message.get("target"))
                if target == user_id or target not in rooms.get(room_id, ()):
                    logger.warning(f"Dropped {signal_type} from {user_id} to {target}: not in room {room_id}")
                    continue
                await manager.send_to_user(target, {
                    "from": user_id, "type": signal_type, "data": message.get("data")
                })

    except (WebSocketDisconnect, RuntimeError):
        # A replaced socket (same user reconnected elsewhere) must not trigger removal.
        if manager.disconnect(user_id, websocket):
            pending_removal[user_id] = asyncio.create_task(_remove_after_grace(user_id, room_id))
