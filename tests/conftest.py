import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="kiro-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["SECRET_KEY"] = "test-secret-key-0123456789-abcdefghijklmnop"
os.environ["ENABLE_DEMO"] = "true"
os.environ["ADMIN_EMAIL"] = "boss@example.com"
os.environ["ADMIN_PASSWORD"] = "correct horse battery"
os.environ["ANTHROPIC_API_KEY"] = ""
os.environ["SLACK_SIGNING_SECRET"] = ""
os.environ["SLACK_BOT_TOKEN"] = ""

import hashlib, hmac, json, time  # noqa: E402
import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from kiro.config import settings  # noqa: E402
from kiro.db import Base, engine, SessionLocal  # noqa: E402
from kiro.main import app  # noqa: E402
from kiro.security import limiter  # noqa: E402
from kiro.models import Channel  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    Base.metadata.drop_all(bind=engine)
    limiter.reset()
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    monkeypatch.setattr(settings, "slack_signing_secret", "")
    monkeypatch.setattr(settings, "slack_bot_token", "")
    monkeypatch.setattr(settings, "allow_signup", False)
    monkeypatch.setattr(settings, "daily_llm_cap", 100)
    monkeypatch.setattr(settings, "chat_rate_per_minute", 100)
    monkeypatch.setattr(settings, "login_rate_per_minute", 100)
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:   # lifespan: create tables, bootstrap admin, seed demo workspace
        yield c


def make_client() -> TestClient:
    return TestClient(app)


@pytest.fixture
def admin(client):
    assert client.post("/api/auth/demo", json={"role": "admin"}).status_code == 200
    return client


@pytest.fixture
def member(client):
    c = make_client()
    assert c.post("/api/auth/demo", json={"role": "member"}).status_code == 200
    return c


def channel_id(name: str) -> int:
    with SessionLocal() as db:
        return db.query(Channel).filter(Channel.name == name).one().id


class Recorder:
    """httpx MockTransport that records requests and replies with a canned response."""
    def __init__(self, status=200, json_body=None):
        self.requests: list[httpx.Request] = []
        self.status, self.json_body = status, json_body if json_body is not None else {}
        self.transport = httpx.MockTransport(self._handle)

    def _handle(self, request):
        self.requests.append(request)
        return httpx.Response(self.status, json=self.json_body)

    def body(self, i=-1):
        return json.loads(self.requests[i].content)


def claude_ok(text="Hello from Claude"):
    return Recorder(200, {"content": [{"type": "text", "text": text}]})


def slack_headers(raw: bytes, secret="shh", ts=None):
    ts = str(ts or int(time.time()))
    sig = "v0=" + hmac.new(secret.encode(), b"v0:" + ts.encode() + b":" + raw, hashlib.sha256).hexdigest()
    return {"X-Slack-Request-Timestamp": ts, "X-Slack-Signature": sig, "Content-Type": "application/json"}
