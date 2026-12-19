from conftest import channel_id


def test_task_lifecycle(member):
    eng = channel_id("#eng-ops")
    t = member.post(f"/api/channels/{eng}/tasks", json={"title": " Ship it ", "owner": "Sam", "due_date": "2030-01-05"}).json()
    assert t["title"] == "Ship it" and t["status"] == "In progress" and t["channel"] == "#eng-ops"
    assert member.patch(f"/api/tasks/{t['id']}", json={"status": "Blocked", "owner": "Priya"}).status_code == 200
    row = next(x for x in member.get(f"/api/tasks?channel_id={eng}").json() if x["id"] == t["id"])
    assert row["status"] == "Blocked" and row["owner"] == "Priya"
    assert member.delete(f"/api/tasks/{t['id']}").status_code == 200
    assert member.delete(f"/api/tasks/{t['id']}").status_code == 404


def test_task_validation(member):
    eng = channel_id("#eng-ops")
    assert member.post(f"/api/channels/{eng}/tasks", json={"title": "  "}).status_code == 400
    assert member.post(f"/api/channels/{eng}/tasks", json={"title": "x", "due_date": "31/12/2030"}).status_code == 400
    tid = member.post(f"/api/channels/{eng}/tasks", json={"title": "x"}).json()["id"]
    assert member.patch(f"/api/tasks/{tid}", json={"status": "Whatever"}).status_code == 400
    assert member.patch(f"/api/tasks/{tid}", json={"due_date": "nope"}).status_code == 400


def test_overview_counts_overdue(member):
    o = member.get("/api/overview").json()
    assert o["overdue"] == 1          # seeded: "Write the rollback runbook" is blocked and past due
    assert o["open_tasks"] == 3       # 4 seeded tasks, 1 is Done


def test_memory_validation(member):
    eng = channel_id("#eng-ops")
    assert member.post(f"/api/channels/{eng}/memories", json={"fact": "   "}).status_code == 400
    assert member.post(f"/api/channels/{eng}/memories", json={"fact": "x" * 1001}).status_code == 422
    assert member.post(f"/api/channels/{eng}/memories", json={"fact": "ok"}).status_code == 201
