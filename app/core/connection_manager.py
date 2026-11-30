from fastapi import WebSocket
from app.core.logging import logger

# Close code sent to an older socket when the same user connects again (e.g. a second tab).
REPLACED_CLOSE_CODE = 4001


class ConnectionManager:
    def __init__(self):
        self.active_connections: dict[str, WebSocket] = {}  # user_id -> websocket

    async def connect(self, client_id, websocket: WebSocket):
        key = str(client_id)
        old = self.active_connections.get(key)
        self.active_connections[key] = websocket
        if old is not None and old is not websocket:
            logger.info(f"User {key} connected again; closing previous socket")
            try:
                await old.close(code=REPLACED_CLOSE_CODE)
            except Exception:
                pass

    def disconnect(self, client_id, websocket: WebSocket) -> bool:
        """Remove the user's socket only if it is still the current one.

        Returns False when the socket was already replaced by a newer connection,
        so the caller must not treat this as the user leaving.
        """
        key = str(client_id)
        if self.active_connections.get(key) is websocket:
            del self.active_connections[key]
            return True
        return False

    async def send_to_user(self, client_id, message: dict):
        key = str(client_id)
        ws = self.active_connections.get(key)
        if ws is None:
            logger.debug(f"send_to_user: {key} not connected, dropping {message.get('type')}")
            return
        try:
            await ws.send_json(message)
        except Exception as e:
            logger.warning(f"send_to_user: failed to send {message.get('type')} to {key}: {e}")
