"""Shared helpers for building the context Claude sees: channel memories + recent channel history."""
from sqlalchemy.orm import Session
from ..models import ChannelMemory, Message

HISTORY_LIMIT = 10


def load_memories(db: Session, channel_id: int) -> list[str]:
    rows = db.query(ChannelMemory).filter(ChannelMemory.channel_id == channel_id).order_by(ChannelMemory.id).all()
    return [m.fact for m in rows]


def load_history(db: Session, channel_id: int, limit: int = HISTORY_LIMIT) -> list[dict]:
    rows = (db.query(Message).filter(Message.channel_id == channel_id)
            .order_by(Message.created_at.desc(), Message.id.desc()).limit(limit).all())
    out = []
    for m in reversed(rows):
        content = f"[{m.author or 'user'}]: {m.content}" if m.role == "user" else m.content
        out.append({"role": m.role, "content": content})
    return out


def store_exchange(db: Session, channel_id: int, user_id: int | None, author: str, question: str,
                   answer: str, source: str) -> None:
    db.add(Message(channel_id=channel_id, user_id=user_id, role="user", source=source, author=author, content=question))
    db.add(Message(channel_id=channel_id, role="assistant", source=source, author="KIRO", content=answer))
    db.commit()
