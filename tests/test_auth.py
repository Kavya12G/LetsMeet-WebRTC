from conftest import register_and_login


def auth_header(token):
    return {"Authorization": f"Bearer {token}"}


def test_register_login_and_me(client):
    tokens = register_and_login(client, "alice")
    assert tokens["token_type"] == "bearer"

    r = client.get("/protected/me", headers=auth_header(tokens["access_token"]))
    assert r.status_code == 200
    assert r.json()["username"] == "alice"
    assert "hashed_password" not in r.json()


def test_register_rejects_duplicates_and_short_password(client):
    register_and_login(client, "alice")
    r = client.post("/auth/register", json={"username": "alice", "email": "other@example.com", "password": "password123"})
    assert r.status_code == 400

    r = client.post("/auth/register", json={"username": "bob", "email": "bob@example.com", "password": "short"})
    assert r.status_code == 422


def test_login_only_needs_email_and_password(client):
    register_and_login(client, "alice")
    r = client.post("/auth/login", json={"email": "alice@example.com", "password": "wrong-password"})
    assert r.status_code == 401


def test_refresh_requires_refresh_token(client):
    tokens = register_and_login(client, "alice")

    r = client.post("/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert r.status_code == 401

    r = client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    assert r.json()["access_token"]


def test_protected_routes_reject_refresh_token(client):
    tokens = register_and_login(client, "alice")
    r = client.get("/protected/me", headers=auth_header(tokens["refresh_token"]))
    assert r.status_code == 401


def test_ice_config_requires_auth(client):
    assert client.get("/protected/ice-config").status_code in (401, 403)
    tokens = register_and_login(client, "alice")
    r = client.get("/protected/ice-config", headers=auth_header(tokens["access_token"]))
    assert r.status_code == 200
    assert r.json()["iceServers"]
