from kiro.config import settings
from kiro.services import llm
from conftest import channel_id, claude_ok, Recorder


def use_claude(monkeypatch, rec):
    monkeypatch.setattr(settings, "anthropic_api_key", "sk-test")
    monkeypatch.setattr(llm, "_transport", rec.transport)


def test_demo_mode_without_key_is_labelled_and_retrieves_from_memory(member):
    eng = channel_id("#eng-ops")
    r = member.post(f"/api/channels/{eng}/chat", json={"message": "When is the launch review?"}).json()
    assert r["mode"] == "demo"
    assert r["answer"].startswith("[DEMO MODE")
    assert "Friday at 10 AM" in r["answer"]


def test_claude_mode_sends_correct_request_and_stores_exchange(member, monkeypatch):
    rec = claude_ok("The review is Fridays at 10.")
    use_claude(monkeypatch, rec)
    eng = channel_id("#eng-ops")
    r = member.post(f"/api/channels/{eng}/chat", json={"message": "When is the review?"}).json()
    assert r == {"answer": "The review is Fridays at 10.", "channel": "#eng-ops", "mode": "claude"}
    req = rec.requests[0]
    assert req.headers["x-api-key"] == "sk-test" and req.headers["anthropic-version"] == "2023-06-01"
    body = rec.body()
    assert body["model"] == settings.anthropic_model
    assert body["messages"][0]["role"] == "user" and body["messages"][-1]["content"].endswith("When is the review?")
    roles = [m["role"] for m in body["messages"]]
    assert all(a != b for a, b in zip(roles, roles[1:]))  # strictly alternating
    msgs = member.get(f"/api/channels/{eng}/messages").json()
    assert msgs[-1]["content"] == "The review is Fridays at 10." and msgs[-2]["author"] == "Sam (Member)"


def test_claude_only_sees_the_selected_channels_memory(member, monkeypatch):
    rec = claude_ok()
    use_claude(monkeypatch, rec)
    sup = channel_id("#support")
    member.post(f"/api/channels/{sup}/chat", json={"message": "What is the launch decision?"})
    system = rec.body()["system"]
    assert "Refund requests over $200" in system
    assert "p95 latency" not in system and "launch review" not in system   # #eng-ops memory must not leak
    assert "escalation budget" not in system                                # nor #support-leads


def test_claude_error_is_generic_and_does_not_leak_provider_body(member, monkeypatch):
    use_claude(monkeypatch, Recorder(500, {"error": "secret provider detail sk-abc"}))
    eng = channel_id("#eng-ops")
    r = member.post(f"/api/channels/{eng}/chat", json={"message": "hi"})
    assert r.status_code == 502 and "secret provider detail" not in r.text and "sk-" not in r.text
    assert member.post(f"/api/channels/{eng}/chat", json={"message": "again"}).status_code == 502
    # failed calls store nothing and do not consume the daily budget
    assert all("again" not in m["content"] for m in member.get(f"/api/channels/{eng}/messages").json())


def test_provider_rate_limit_maps_to_503(member, monkeypatch):
    use_claude(monkeypatch, Recorder(429, {}))
    eng = channel_id("#eng-ops")
    assert member.post(f"/api/channels/{eng}/chat", json={"message": "hi"}).status_code == 503


def test_daily_cap_falls_back_to_demo(member, monkeypatch):
    rec = claude_ok()
    use_claude(monkeypatch, rec)
    monkeypatch.setattr(settings, "daily_llm_cap", 2)
    eng = channel_id("#eng-ops")
    modes = [member.post(f"/api/channels/{eng}/chat", json={"message": "launch review?"}).json()["mode"] for _ in range(4)]
    assert modes == ["claude", "claude", "demo", "demo"]
    assert len(rec.requests) == 2   # the cap really stopped paid calls


def test_failed_calls_do_not_consume_cap(member, monkeypatch):
    use_claude(monkeypatch, Recorder(500, {}))
    monkeypatch.setattr(settings, "daily_llm_cap", 1)
    eng = channel_id("#eng-ops")
    for _ in range(3):
        assert member.post(f"/api/channels/{eng}/chat", json={"message": "x"}).status_code == 502
    use_claude(monkeypatch, claude_ok())
    assert member.post(f"/api/channels/{eng}/chat", json={"message": "x"}).json()["mode"] == "claude"


def test_chat_rate_limit_per_user(member, monkeypatch):
    monkeypatch.setattr(settings, "chat_rate_per_minute", 2)
    eng = channel_id("#eng-ops")
    codes = [member.post(f"/api/channels/{eng}/chat", json={"message": "hi"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_chat_input_validation(member):
    eng = channel_id("#eng-ops")
    assert member.post(f"/api/channels/{eng}/chat", json={"message": ""}).status_code == 422
    assert member.post(f"/api/channels/{eng}/chat", json={"message": "x" * 4001}).status_code == 422


def test_summary_uses_channel_history(member, monkeypatch):
    rec = claude_ok("Summary text")
    use_claude(monkeypatch, rec)
    eng = channel_id("#eng-ops")
    member.post(f"/api/channels/{eng}/chat", json={"message": "We are blocked on the rollback runbook"})
    r = member.post(f"/api/channels/{eng}/summary").json()
    assert r == {"summary": "Summary text", "mode": "claude"}
    assert "blocked on the rollback runbook" in rec.body()["messages"][-1]["content"]


def test_summary_empty_channel(member):
    sup = channel_id("#support")
    r = member.post(f"/api/channels/{sup}/summary").json()
    assert "No messages yet" in r["summary"]


def test_normalise_merges_and_drops_leading_assistant():
    out = llm._normalise([{"role": "assistant", "content": "a"}, {"role": "user", "content": "u1"},
                          {"role": "user", "content": "u2"}, {"role": "assistant", "content": "a2"}], "q")
    assert [m["role"] for m in out] == ["user", "assistant", "user"]
    assert out[0]["content"] == "u1\nu2"


def test_demo_retrieval_ignores_stopwords(member):
    eng = channel_id("#eng-ops")
    a = member.post(f"/api/channels/{eng}/chat", json={"message": "When is the launch review?"}).json()["answer"]
    assert "Friday at 10 AM" in a and "On-call" not in a
