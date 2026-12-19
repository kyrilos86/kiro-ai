import json
import logging

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from sqlalchemy.exc import IntegrityError

from ..config import settings
from ..db import SessionLocal
from ..models import Channel, SlackEvent
from ..services import llm, slack
from ..services.context import load_memories, load_history, store_exchange

log = logging.getLogger("kiro.slack")
router = APIRouter()

NOT_LINKED = ("This Slack channel is not linked to a KIRO channel yet. "
              "A KIRO admin can link it in the dashboard (Admin > Slack channel ID).")


async def handle_mention(event: dict) -> None:
    """Runs after the HTTP 200 has been returned to Slack (Slack requires a reply within 3 seconds)."""
    slack_channel = event.get("channel", "")
    thread_ts = event.get("thread_ts") or event.get("ts")
    question = slack.strip_mentions(event.get("text", ""))
    try:
        with SessionLocal() as db:
            ch = db.query(Channel).filter(Channel.slack_channel_id == slack_channel).first()
            if not ch:
                await slack.post_message(slack_channel, NOT_LINKED, thread_ts)
                return
            if not question:
                await slack.post_message(slack_channel, "Ask me something, for example: @KIRO what did we decide about the launch?", thread_ts)
                return
            ch_id, ch_name = ch.id, ch.name
            memories, history = load_memories(db, ch_id), load_history(db, ch_id)
            db.rollback()
            author = f"slack:{event.get('user', 'unknown')}"
            answer, _mode = await llm.ask(ch_name, f"[{author}]: {question}", memories, history, kind="chat")
            store_exchange(db, ch_id, None, author, question, answer, "slack")
        await slack.post_message(slack_channel, answer, thread_ts)
    except Exception:
        log.exception("Failed to handle Slack mention")
        await slack.post_message(slack_channel, "Sorry, I hit an error answering that. Please try again.", thread_ts)


@router.post("/slack/events")
async def slack_events(request: Request, background: BackgroundTasks):
    # Fail closed: without both secrets we neither accept events nor pretend to be integrated.
    if not settings.slack_configured:
        raise HTTPException(503, "Slack integration is not configured")
    raw = await request.body()
    if not slack.verify_signature(raw, request.headers.get("X-Slack-Request-Timestamp", ""),
                                  request.headers.get("X-Slack-Signature", ""), settings.slack_signing_secret):
        raise HTTPException(401, "Invalid Slack signature")
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(400, "Invalid JSON")
    if body.get("type") == "url_verification":
        return {"challenge": body.get("challenge")}
    event = body.get("event") or {}
    if body.get("type") != "event_callback" or event.get("type") != "app_mention":
        return {"ok": True}
    if event.get("bot_id") or event.get("subtype"):  # never answer bots (including ourselves)
        return {"ok": True}
    event_id = body.get("event_id", "")
    with SessionLocal() as db:
        try:
            db.add(SlackEvent(event_id=event_id)); db.commit()
        except IntegrityError:
            db.rollback()
            return {"ok": True, "duplicate": True}  # Slack retry: already handled
    background.add_task(handle_mention, event)
    return {"ok": True}
