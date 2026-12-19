import json
from kiro.config import settings
from kiro.services import slack, llm
from kiro.db import SessionLocal
from kiro.models import Message
from conftest import channel_id, slack_headers, Recorder, claude_ok

SECRET = "shh"


def configure(monkeypatch, post_ok=True):
    monkeypatch.setattr(settings, "slack_signing_secret", SECRET)
    monkeypatch.setattr(settings, "slack_bot_token", "xoxb-test")
    rec = Recorder(200, {"ok": post_ok} if post_ok else {"ok": False, "error": "channel_not_found"})
    monkeypatch.setattr(slack, "_transport", rec.transport)
    return rec


def send(client, payload: dict, **kw):
    raw = json.dumps(payload).encode()
    return client.post("/slack/events", content=raw, headers=slack_headers(raw, SECRET, **kw))


def mention(text="<@UKIRO> when is the launch review?", channel="C0ENGOPS01", event_id="Ev1", **extra):
    return {"type": "event_callback", "event_id": event_id,
            "event": {"type": "app_mention", "user": "U123", "text": text, "channel": channel, "ts": "1700000000.000100", **extra}}


def link(admin, name="#eng-ops", slack_id="C0ENGOPS01"):
    assert admin.patch(f"/api/channels/{channel_id(name)}", json={"slack_channel_id": slack_id}).status_code == 200


def test_not_configured_fails_closed(client):
    assert client.post("/slack/events", json={"type": "url_verification", "challenge": "x"}).status_code == 503


def test_only_signing_secret_is_not_enough(client, monkeypatch):
    monkeypatch.setattr(settings, "slack_signing_secret", SECRET)   # no bot token: cannot reply, so not "configured"
    assert client.post("/slack/events", json={}).status_code == 503


def test_bad_signature_and_stale_timestamp_rejected(client, monkeypatch):
    configure(monkeypatch)
    raw = json.dumps({"type": "url_verification", "challenge": "abc"}).encode()
    assert client.post("/slack/events", content=raw, headers=slack_headers(raw, "wrong-secret")).status_code == 401
    assert client.post("/slack/events", content=raw, headers=slack_headers(raw, SECRET, ts=1)).status_code == 401
    assert client.post("/slack/events", content=raw, headers={}).status_code == 401
    assert client.post("/slack/events", content=raw, headers={"X-Slack-Request-Timestamp": "abc", "X-Slack-Signature": "v0=x"}).status_code == 401


def test_url_verification(client, monkeypatch):
    configure(monkeypatch)
    r = send(client, {"type": "url_verification", "challenge": "abc123"})
    assert r.status_code == 200 and r.json() == {"challenge": "abc123"}


def test_mention_in_linked_channel_replies_in_thread_using_channel_memory(admin, monkeypatch):
    rec = configure(monkeypatch)
    link(admin)
    assert send(admin, mention()).status_code == 200
    assert len(rec.requests) == 1
    req = rec.requests[0]
    assert req.url.path.endswith("/chat.postMessage") and req.headers["authorization"] == "Bearer xoxb-test"
    body = rec.body()
    assert body["channel"] == "C0ENGOPS01" and body["thread_ts"] == "1700000000.000100"
    assert "Friday at 10 AM" in body["text"]          # demo-mode retrieval from #eng-ops memory
    with SessionLocal() as db:
        rows = db.query(Message).filter(Message.channel_id == channel_id("#eng-ops"), Message.source == "slack").all()
    assert {r.role for r in rows} == {"user", "assistant"}
    assert any(r.author == "slack:U123" and "<@" not in r.content for r in rows)   # mention stripped


def test_mention_uses_claude_when_configured(admin, monkeypatch):
    rec = configure(monkeypatch)
    link(admin)
    claude = claude_ok("Fridays at 10.")
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-test")
    monkeypatch.setattr(llm, "_transport", claude.transport)
    send(admin, mention())
    assert rec.body()["text"] == "Fridays at 10." and len(claude.requests) == 1


def test_slack_retry_with_same_event_id_replies_once(admin, monkeypatch):
    rec = configure(monkeypatch)
    link(admin)
    send(admin, mention(event_id="EvDup"))
    r = send(admin, mention(event_id="EvDup"))
    assert r.json().get("duplicate") is True and len(rec.requests) == 1


def test_unlinked_channel_gets_helpful_message_and_no_data(admin, monkeypatch):
    rec = configure(monkeypatch)
    send(admin, mention(channel="C0UNKNOWN01"))
    assert "not linked" in rec.body()["text"]
    assert "Friday" not in rec.body()["text"]


def test_slack_mapping_isolates_channels(admin, monkeypatch):
    rec = configure(monkeypatch)
    link(admin, "#support", "C0SUPPORT01")
    send(admin, mention(text="<@UKIRO> when is the launch review?", channel="C0SUPPORT01"))
    assert "Friday" not in rec.body()["text"]   # #eng-ops memory must not answer inside the #support channel


def test_bot_messages_and_other_events_are_ignored(admin, monkeypatch):
    rec = configure(monkeypatch)
    link(admin)
    send(admin, mention(event_id="EvBot", bot_id="B1"))
    send(admin, mention(event_id="EvSub", subtype="message_changed"))
    send(admin, {"type": "event_callback", "event_id": "EvMsg", "event": {"type": "message", "text": "hi", "channel": "C0ENGOPS01"}})
    assert rec.requests == []


def test_empty_mention_gets_usage_hint(admin, monkeypatch):
    rec = configure(monkeypatch)
    link(admin)
    send(admin, mention(text="<@UKIRO>"))
    assert "Ask me something" in rec.body()["text"]


def test_slack_api_failure_does_not_crash_the_endpoint(admin, monkeypatch):
    configure(monkeypatch, post_ok=False)
    link(admin)
    assert send(admin, mention()).status_code == 200   # Slack must always get a 200; failure is only logged


def test_llm_failure_in_slack_posts_apology(admin, monkeypatch):
    rec = configure(monkeypatch)
    link(admin)
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-test")
    monkeypatch.setattr(llm, "_transport", Recorder(500, {}).transport)
    send(admin, mention())
    assert "error" in rec.body()["text"].lower()


def test_signature_helper_matches_slack_algorithm():
    # Reference vector from Slack's docs ("Verifying requests from Slack")
    secret = "8f742231b10e8888abcd99yyyzzz85a5"
    ts = "1531420618"
    raw = b"token=xyzz0WbapA4vBCDEFasx0q6G&team_id=T1DC2JH3J&team_domain=testteamnow&channel_id=G8PSS9T3V&channel_name=foobar&user_id=U2CERLKJA&user_name=roadrunner&command=%2Fwebhook-collect&text=&response_url=https%3A%2F%2Fhooks.slack.com%2Fcommands%2FT1DC2JH3J%2F397700885554%2F96rGlfmibIGlgcZRskXaIFfN&trigger_id=398738663015.47445629121.803a0bc887a14d10d2c447fce8b6703c"
    sig = "v0=a2114d57b48eac39b9ad189dd8316235a7b4a8d21a10bd27519666489c69b503"
    assert slack.verify_signature(raw, ts, sig, secret, now=1531420618 + 10)
    assert not slack.verify_signature(raw, ts, sig, secret, now=1531420618 + 10_000)
    assert not slack.verify_signature(raw + b"x", ts, sig, secret, now=1531420618)
