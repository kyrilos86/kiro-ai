from conftest import channel_id, make_client


def names(resp):
    return {c["name"] for c in resp.json()}


def test_member_sees_only_their_channels(admin, member):
    assert "#support-leads" in names(admin.get("/api/channels"))
    got = names(member.get("/api/channels"))
    assert "#eng-ops" in got and "#support-leads" not in got


def test_member_cannot_touch_hidden_channel_anywhere(member):
    hidden = channel_id("#support-leads")
    probes = [
        member.get(f"/api/channels/{hidden}/memories"),
        member.post(f"/api/channels/{hidden}/memories", json={"fact": "x"}),
        member.get(f"/api/channels/{hidden}/messages"),
        member.get(f"/api/channels/{hidden}/members"),
        member.post(f"/api/channels/{hidden}/chat", json={"message": "hi"}),
        member.post(f"/api/channels/{hidden}/summary"),
        member.post(f"/api/channels/{hidden}/tasks", json={"title": "x"}),
        member.get(f"/api/tasks?channel_id={hidden}"),
    ]
    assert [p.status_code for p in probes] == [404] * len(probes)  # 404, so existence is not revealed


def test_hidden_channel_data_never_appears_in_lists(admin, member):
    leads = channel_id("#support-leads")
    admin.post(f"/api/channels/{leads}/tasks", json={"title": "Secret reorg plan"})
    assert "Secret reorg plan" not in member.get("/api/tasks").text
    assert "Secret reorg plan" in admin.get("/api/tasks").text
    # overview counts are scoped too
    assert member.get("/api/overview").json()["channels"] == 4
    assert admin.get("/api/overview").json()["channels"] == 5


def test_task_in_hidden_channel_cannot_be_changed_or_deleted(admin, member):
    leads = channel_id("#support-leads")
    tid = admin.post(f"/api/channels/{leads}/tasks", json={"title": "Secret"}).json()["id"]
    assert member.patch(f"/api/tasks/{tid}", json={"status": "Done"}).status_code == 404
    assert member.delete(f"/api/tasks/{tid}").status_code == 404
    assert admin.patch(f"/api/tasks/{tid}", json={"status": "Done"}).status_code == 200


def test_only_admin_manages_channels_users_and_membership(admin, member):
    assert member.post("/api/channels", json={"name": "#new"}).status_code == 403
    assert member.get("/api/users").status_code == 403
    assert member.post("/api/users", json={"email": "z@z.co", "name": "Z", "password": "longenough1"}).status_code == 403
    leads = channel_id("#support-leads")
    assert member.post(f"/api/channels/{leads}/members", json={"email": "sam@kiro.demo"}).status_code == 403
    assert member.delete(f"/api/channels/{leads}").status_code == 403
    assert member.patch(f"/api/channels/{leads}", json={"slack_channel_id": "C0123456789"}).status_code == 403
    assert admin.post("/api/channels", json={"name": "New Channel"}).json()["name"] == "#new-channel"


def test_admin_grants_and_revokes_access(admin, member):
    leads = channel_id("#support-leads")
    assert member.get(f"/api/channels/{leads}/memories").status_code == 404
    assert admin.post(f"/api/channels/{leads}/members", json={"email": "sam@kiro.demo"}).status_code == 201
    r = member.get(f"/api/channels/{leads}/memories")
    assert r.status_code == 200 and "escalation budget" in r.text
    sam_id = next(u["id"] for u in admin.get("/api/users").json() if u["email"] == "sam@kiro.demo")
    assert admin.delete(f"/api/channels/{leads}/members/{sam_id}").status_code == 200
    assert member.get(f"/api/channels/{leads}/memories").status_code == 404


def test_admin_creates_user_who_can_log_in_with_no_access(admin):
    r = admin.post("/api/users", json={"email": "Pat@Team.io", "name": "Pat", "password": "longenough1"})
    assert r.status_code == 201
    pat = make_client()
    assert pat.post("/api/auth/login", json={"email": "pat@team.io", "password": "longenough1"}).status_code == 200
    assert pat.get("/api/channels").json() == []
    assert admin.post("/api/users", json={"email": "pat@team.io", "name": "P", "password": "longenough1"}).status_code == 409
    assert admin.post("/api/users", json={"email": "q@team.io", "name": "Q", "password": "longenough1", "role": "root"}).status_code == 400


def test_memory_deletion_rules(admin, member):
    eng = channel_id("#eng-ops")
    admin_mem = admin.get(f"/api/channels/{eng}/memories").json()[0]["id"]  # seeded by the admin
    assert member.delete(f"/api/channels/{eng}/memories/{admin_mem}").status_code == 403
    mine = member.post(f"/api/channels/{eng}/memories", json={"fact": "Sam's fact"}).json()["id"]
    assert member.delete(f"/api/channels/{eng}/memories/{mine}").status_code == 200
    assert admin.delete(f"/api/channels/{eng}/memories/{admin_mem}").status_code == 200


def test_channel_name_validation_and_duplicates(admin):
    assert admin.post("/api/channels", json={"name": "bad name!"}).status_code == 400
    assert admin.post("/api/channels", json={"name": "#general"}).status_code == 409


def test_deleting_channel_removes_its_data(admin):
    cid = admin.post("/api/channels", json={"name": "#temp"}).json()["id"]
    admin.post(f"/api/channels/{cid}/memories", json={"fact": "temp fact"})
    admin.post(f"/api/channels/{cid}/tasks", json={"title": "temp task"})
    assert admin.delete(f"/api/channels/{cid}").status_code == 200
    assert "temp task" not in admin.get("/api/tasks").text
    assert admin.get(f"/api/channels/{cid}/memories").status_code == 404


def test_slack_id_linking_validation(admin):
    eng = channel_id("#eng-ops")
    assert admin.patch(f"/api/channels/{eng}", json={"slack_channel_id": "nonsense"}).status_code == 400
    assert admin.patch(f"/api/channels/{eng}", json={"slack_channel_id": "C0ENGOPS01"}).json()["slack_channel_id"] == "C0ENGOPS01"
    sup = channel_id("#support")
    assert admin.patch(f"/api/channels/{sup}", json={"slack_channel_id": "C0ENGOPS01"}).status_code == 409
    assert admin.patch(f"/api/channels/{eng}", json={"slack_channel_id": ""}).json()["slack_channel_id"] is None
