import jwt
from kiro.config import settings
from kiro.security import hash_password, verify_password, COOKIE_NAME
from conftest import make_client


def test_requires_login(client):
    for path in ("/api/channels", "/api/tasks", "/api/overview", "/api/auth/me"):
        assert client.get(path).status_code == 401


def test_bootstrap_admin_can_login(client):
    r = client.post("/api/auth/login", json={"email": "boss@example.com", "password": "correct horse battery"})
    assert r.status_code == 200 and r.json()["role"] == "admin"
    assert client.get("/api/auth/me").json()["email"] == "boss@example.com"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_wrong_password_rejected(client):
    r = client.post("/api/auth/login", json={"email": "boss@example.com", "password": "nope"})
    assert r.status_code == 401
    assert client.post("/api/auth/login", json={"email": "ghost@example.com", "password": "x"}).status_code == 401


def test_password_is_hashed_and_verifiable():
    h = hash_password("secret-pass-1")
    assert "secret-pass-1" not in h and h != hash_password("secret-pass-1")  # salted
    assert verify_password("secret-pass-1", h) and not verify_password("wrong", h)
    assert not verify_password("x", "garbage")


def test_signup_disabled_by_default(client):
    r = client.post("/api/auth/signup", json={"email": "a@b.co", "name": "A", "password": "longenough1"})
    assert r.status_code == 403


def test_signup_when_enabled_makes_plain_member_with_no_channels(client, monkeypatch):
    monkeypatch.setattr(settings, "allow_signup", True)
    r = client.post("/api/auth/signup", json={"email": "New@B.co", "name": "New", "password": "longenough1"})
    assert r.status_code == 200 and r.json()["role"] == "member" and r.json()["email"] == "new@b.co"
    assert client.get("/api/channels").json() == []
    assert client.post("/api/auth/signup", json={"email": "new@b.co", "name": "N", "password": "longenough1"}).status_code == 409
    assert client.post("/api/auth/signup", json={"email": "bad", "name": "N", "password": "longenough1"}).status_code == 400
    assert client.post("/api/auth/signup", json={"email": "c@d.co", "name": "N", "password": "short"}).status_code == 400


def test_logout_clears_session(admin):
    assert admin.get("/api/auth/me").status_code == 200
    admin.post("/api/auth/logout")
    assert admin.get("/api/auth/me").status_code == 401


def test_demo_accounts_cannot_use_password_login(client):
    assert client.post("/api/auth/login", json={"email": "admin@kiro.demo", "password": ""}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "sam@kiro.demo", "password": "password"}).status_code == 401


def test_demo_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "enable_demo", False)
    assert client.post("/api/auth/demo", json={"role": "admin"}).status_code == 404


def test_forged_and_expired_tokens_rejected(client):
    forged = jwt.encode({"sub": "1"}, "another-secret", algorithm="HS256")
    client.cookies.set(COOKIE_NAME, forged)
    assert client.get("/api/auth/me").status_code == 401
    expired = jwt.encode({"sub": "1", "exp": 1}, settings.secret_key, algorithm="HS256")
    client.cookies.set(COOKIE_NAME, expired)
    assert client.get("/api/auth/me").status_code == 401


def test_login_is_rate_limited(client, monkeypatch):
    monkeypatch.setattr(settings, "login_rate_per_minute", 3)
    codes = [client.post("/api/auth/login", json={"email": "x@y.co", "password": "bad"}).status_code for _ in range(5)]
    assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]


def test_security_headers_and_health(client):
    r = client.get("/healthz")
    assert r.json()["status"] == "ok"
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert client.get("/").status_code == 200
