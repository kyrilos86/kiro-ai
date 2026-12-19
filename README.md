# KIRO AI v2.0: Team Operations Assistant

An AI assistant for teams: **channel-scoped memory**, **task tracking**, **weekly summaries** and a **Slack bot**, behind real authentication and per-channel permissions.

![Assistant answering from channel memory](docs/screenshots/03-assistant-eng-ops.png)

> **Demo video:** [`docs/demo/kiro-demo.mp4`](docs/demo/kiro-demo.mp4) (21 s walkthrough, recorded from the automated browser test)

## What is verified, and how

This table is deliberately strict: "Automated" means a test in this repo proves it on every run. "Live check needed" means the code exists and is tested against a mock of the external service, but I have not yet run it against the real service.

| Capability | Status | Evidence |
|---|---|---|
| Sign-in (scrypt hashes, signed HttpOnly cookie), demo logins | Automated | `tests/test_auth.py` |
| Roles (Admin / Member) and per-channel membership | Automated | `tests/test_permissions.py`: members get 404 on channels they are not in, across every endpoint |
| Channel isolation of memory, tasks, chat, summaries | Automated | permission tests + `test_claude_only_sees_the_selected_channels_memory` |
| Claude integration (request shape, errors, daily cost cap, rate limits) | Automated against a mocked API | `tests/test_chat_llm.py` |
| **Claude live call with a real API key** | **Live check needed** | see `docs/GO_LIVE_CHECKLIST.md` step 2 |
| Slack bot (signature verification, replies via `chat.postMessage`, retries de-duplicated) | Automated against a mocked Slack | `tests/test_slack.py` (includes Slack's published signature test vector) |
| **Slack bot in a real workspace** | **Live check needed** | checklist step 3 |
| Browser journey: login, chat, memory, tasks, reports, admin, mobile layout | Automated | `e2e/test_e2e.py` (Playwright) |
| **Public deployment** | **Live check needed** | checklist step 4 (Dockerfile + `render.yaml` included, image build not yet run) |

Update the three "Live check needed" rows once you have actually done them.

## Features
- **Channel memory**: durable facts per channel; the assistant answers from the selected channel only.
- **AI assistant**: Claude with the channel's memory and recent history as context. Without an API key, or once the daily cap is reached, it falls back to a clearly labelled **demo mode** (retrieval from saved memory, no model call).
- **Tasks**: per-channel, with owner, due date, status and overdue tracking.
- **Weekly summaries** from channel history.
- **Admin**: create channels and users, manage members, link a Slack channel.
- **Slack**: `@KIRO question` in a linked channel gets a threaded answer from that channel's memory.

## Architecture
```
Browser (vanilla JS, no inline scripts, strict CSP)
   │  cookie session
FastAPI ── routers: auth · channels · work (memories/tasks) · chat · slack
   │         deps: current_user → get_channel_for (404 unless member/admin)
   ├─ services/llm.py     Claude call, daily cap, demo fallback
   ├─ services/slack.py   signature check, chat.postMessage
   └─ SQLAlchemy → SQLite (dev) / PostgreSQL (prod)
```
Design decisions worth discussing in an interview:
- **404 instead of 403** for channels you cannot access, so channel existence is not revealed.
- **Fail-closed Slack endpoint**: without both the signing secret and the bot token it returns 503; a missing secret never disables verification (the v1 behaviour).
- **Slack must get a 200 within 3 s**, so the AI call runs in a background task; event ids are stored so Slack retries never produce a second reply.
- **Cost guard** for a public demo: atomic daily counter, per-user rate limit; failed calls are not charged against the cap.
- Prompt-injection hygiene: memories and messages are passed as delimited data with an instruction not to follow them.

## Run locally
```bash
python3 -m venv .venv && source .venv/bin/activate     # Windows: py -m venv .venv ; .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env        # Windows: copy .env.example .env
# in .env set at least: ENABLE_DEMO=true   (and optionally ANTHROPIC_API_KEY)
uvicorn kiro.main:app --reload
```
Open http://127.0.0.1:8000 and click **Try demo as Member** / **Try demo as Admin**.

## Tests
```bash
python -m pytest tests -q                       # 54 backend tests
python -m playwright install chromium
python -m pytest e2e -q                         # browser end-to-end
```

## Configuration
All settings are environment variables; see [`.env.example`](.env.example).

## Known limitations (honest list)
- No database migrations yet (tables are created on startup); add Alembic before changing the schema in production.
- Rate limiting is in process memory: correct for one instance, needs Redis to scale out.
- Slack users are not mapped to KIRO users: anyone in a linked Slack channel can ask the bot, so link only channels whose members may see that KIRO channel's memory.
- The shared public demo accounts are writable by all visitors; reset the database periodically.
- No email verification or password reset.
