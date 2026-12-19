from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_user, get_channel_for
from ..models import Message, User
from ..security import limiter
from ..services import llm
from ..services.context import load_memories, load_history, store_exchange

router = APIRouter(prefix="/api")


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


@router.post("/channels/{channel_id}/chat")
async def chat(channel_id: int, data: ChatIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ch = get_channel_for(db, user, channel_id)
    limiter.check(f"chat:{user.id}", settings.chat_rate_per_minute)
    question = data.message.strip()
    memories, history = load_memories(db, ch.id), load_history(db, ch.id)
    db.rollback()  # end the read transaction so the DB connection is not held during the slow AI call
    answer, mode = await llm.ask(ch.name, f"[{user.name}]: {question}", memories, history, kind="chat")
    store_exchange(db, ch.id, user.id, user.name, question, answer, "web")
    return {"answer": answer, "channel": ch.name, "mode": mode}


@router.post("/channels/{channel_id}/summary")
async def summary(channel_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ch = get_channel_for(db, user, channel_id)
    limiter.check(f"chat:{user.id}", settings.chat_rate_per_minute)
    rows = (db.query(Message).filter(Message.channel_id == ch.id)
            .order_by(Message.created_at.desc(), Message.id.desc()).limit(30).all())
    if not rows:
        return {"summary": "No messages yet in this channel. Start a conversation to create a summary.", "mode": "none"}
    history = [{"role": m.role, "content": m.content} for m in reversed(rows)]
    transcript = "\n".join(f"{m.author or m.role}: {m.content}" for m in reversed(rows))
    memories = load_memories(db, ch.id)
    db.rollback()
    prompt = ("Create a concise weekly team summary for this channel. Include themes, blockers, decisions and "
              "follow-ups. Do not invent facts.\n\n<conversation>\n" + transcript + "\n</conversation>")
    text, mode = await llm.ask(ch.name, prompt, memories, history, kind="summary")
    return {"summary": text, "mode": mode}
