from contextlib import ExitStack

import pytest
from starlette.websockets import WebSocketDisconnect

from conftest import register_and_login


def ws_url(tokens, room):
    return f"/ws?token={tokens['access_token']}&room={room}"


def user_id(client, tokens):
    r = client.get("/protected/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    return r.json()["id"]


def join_as_host(stack, client, tokens, room):
    sock = stack.enter_context(client.websocket_connect(ws_url(tokens, room)))
    msg = sock.receive_json()
    assert msg["type"] == "existing_users" and msg["is_host"] is True
    return sock


def join_and_get_admitted(stack, client, tokens, room, host):
    sock = stack.enter_context(client.websocket_connect(ws_url(tokens, room)))
    assert sock.receive_json()["type"] == "waiting_admission"
    request = host.receive_json()
    assert request["type"] == "admission_request"
    host.send_json({"type": "admit_user", "user_id": request["user_id"]})
    assert sock.receive_json()["type"] == "existing_users"
    assert host.receive_json()["type"] == "new_user"
    return sock


def test_ws_rejects_missing_and_refresh_tokens(client):
    tokens = register_and_login(client, "alice")

    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/ws?room=r1"):
            pass
    assert exc.value.code == 1008

    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect(f"/ws?token={tokens['refresh_token']}&room=r1"):
            pass
    assert exc.value.code == 1008


def test_only_host_can_admit(client):
    alice = register_and_login(client, "alice")
    bob = register_and_login(client, "bob")
    carol = register_and_login(client, "carol")

    with ExitStack() as stack:
        host = join_as_host(stack, client, alice, "r1")
        guest = join_and_get_admitted(stack, client, bob, "r1", host)

        joiner = stack.enter_context(client.websocket_connect(ws_url(carol, "r1")))
        assert joiner.receive_json()["type"] == "waiting_admission"
        request = host.receive_json()
        assert request["type"] == "admission_request"

        # A non-host trying to admit is ignored, so the host's deny is what decides.
        guest.send_json({"type": "admit_user", "user_id": request["user_id"]})
        host.send_json({"type": "deny_user", "user_id": request["user_id"]})
        assert joiner.receive_json()["type"] == "admission_denied"


def test_signaling_cannot_cross_rooms(client):
    alice = register_and_login(client, "alice")
    bob = register_and_login(client, "bob")
    dave = register_and_login(client, "dave")
    erin = register_and_login(client, "erin")

    with ExitStack() as stack:
        a = join_as_host(stack, client, alice, "room1")
        b = join_and_get_admitted(stack, client, bob, "room1", a)
        d = join_as_host(stack, client, dave, "room2")
        e = join_and_get_admitted(stack, client, erin, "room2", d)

        dave_id = user_id(client, dave)
        bob_id = user_id(client, bob)

        a.send_json({"type": "offer", "target": dave_id, "data": {"sdp": "x"}})
        a.send_json({"type": "offer", "target": bob_id, "data": {"sdp": "y"}})
        # Bob getting the second offer proves the server already handled the first one.
        assert b.receive_json()["data"] == {"sdp": "y"}

        e.send_json({"type": "chat", "message": "hi"})
        assert d.receive_json()["type"] == "chat"


def test_same_user_second_tab_replaces_first(client):
    alice = register_and_login(client, "alice")

    with ExitStack() as stack:
        tab1 = join_as_host(stack, client, alice, "r1")
        tab2 = stack.enter_context(client.websocket_connect(ws_url(alice, "r1")))

        with pytest.raises(WebSocketDisconnect) as exc:
            tab1.receive_json()
        assert exc.value.code == 4001

        msg = tab2.receive_json()
        assert msg["type"] == "existing_users"
        assert msg["is_reconnect"] is True and msg["is_host"] is True
