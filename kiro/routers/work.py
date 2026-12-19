"""Channel memories, tasks, chat history, overview. Every route checks channel access first."""
from datetime import date
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_user, get_channel_for, accessible_channel_ids
from ..models import Channel, ChannelMemory, Message, Task, User

router = APIRouter(prefix="/api")
STATUSES = ("In progress", "Blocked", "Done")


class MemoryIn(BaseModel):
    fact: str = Field(min_length=1, max_length=1000)


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=240)
    owner: str = Field(default="Unassigned", max_length=120)
    due_date: str | None = None


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=240)
    owner: str | None = Field(default=None, max_length=120)
    status: str | None = None
    due_date: str | None = None


def _check_date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise HTTPException(400, "Due date must look like 2026-12-31")


# ---------- memories ----------
def memory_out(m: ChannelMemory) -> dict:
    return {"id": m.id, "channel_id": m.channel_id, "fact": m.fact, "created_at": m.created_at.isoformat()}


@router.get("/channels/{channel_id}/memories")
def list_memories(channel_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_channel_for(db, user, channel_id)
    rows = db.query(ChannelMemory).filter(ChannelMemory.channel_id == channel_id).order_by(ChannelMemory.created_at.desc()).all()
    return [memory_out(m) for m in rows]


@router.post("/channels/{channel_id}/memories", status_code=201)
def add_memory(channel_id: int, data: MemoryIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_channel_for(db, user, channel_id)
    fact = data.fact.strip()
    if not fact:
        raise HTTPException(400, "Fact is required")
    row = ChannelMemory(channel_id=channel_id, fact=fact, created_by=user.id)
    db.add(row); db.commit()
    return memory_out(row)


@router.delete("/channels/{channel_id}/memories/{memory_id}")
def delete_memory(channel_id: int, memory_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_channel_for(db, user, channel_id)
    row = db.query(ChannelMemory).filter_by(id=memory_id, channel_id=channel_id).first()
    if not row:
        raise HTTPException(404, "Memory not found")
    if user.role != "admin" and row.created_by != user.id:
        raise HTTPException(403, "Only the author or an admin can delete this memory")
    db.delete(row); db.commit()
    return {"ok": True}


# ---------- tasks ----------
def task_out(t: Task, channel_name: str | None = None) -> dict:
    return {"id": t.id, "channel_id": t.channel_id, "channel": channel_name, "title": t.title,
            "owner": t.owner, "status": t.status, "due_date": t.due_date}


@router.get("/tasks")
def list_tasks(channel_id: int | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if channel_id is not None:
        get_channel_for(db, user, channel_id)
        ids = [channel_id]
    else:
        ids = accessible_channel_ids(db, user)
    if not ids:
        return []
    names = {c.id: c.name for c in db.query(Channel).filter(Channel.id.in_(ids))}
    rows = db.query(Task).filter(Task.channel_id.in_(ids)).order_by(Task.created_at.desc()).all()
    return [task_out(t, names.get(t.channel_id)) for t in rows]


@router.post("/channels/{channel_id}/tasks", status_code=201)
def add_task(channel_id: int, data: TaskIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ch = get_channel_for(db, user, channel_id)
    title = data.title.strip()
    if not title:
        raise HTTPException(400, "Task title is required")
    row = Task(channel_id=ch.id, title=title, owner=data.owner.strip() or "Unassigned",
               due_date=_check_date(data.due_date), created_by=user.id)
    db.add(row); db.commit()
    return task_out(row, ch.name)


def _task_for(db: Session, user: User, task_id: int) -> Task:
    row = db.get(Task, task_id)
    if not row:
        raise HTTPException(404, "Task not found")
    get_channel_for(db, user, row.channel_id)  # 404 if the user has no access to its channel
    return row


@router.patch("/tasks/{task_id}")
def update_task(task_id: int, data: TaskPatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = _task_for(db, user, task_id)
    fields = data.model_dump(exclude_unset=True)
    if "status" in fields:
        if fields["status"] not in STATUSES:
            raise HTTPException(400, "Status must be one of: " + ", ".join(STATUSES))
        row.status = fields["status"]
    if "owner" in fields:
        row.owner = (fields["owner"] or "").strip() or "Unassigned"
    if "title" in fields and fields["title"] is not None:
        row.title = fields["title"].strip()
    if "due_date" in fields:
        row.due_date = _check_date(fields["due_date"])
    db.commit()
    return task_out(row)


@router.delete("/tasks/{task_id}")
def delete_task(task_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = _task_for(db, user, task_id)
    db.delete(row); db.commit()
    return {"ok": True}


# ---------- messages + overview ----------
@router.get("/channels/{channel_id}/messages")
def list_messages(channel_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    get_channel_for(db, user, channel_id)
    rows = db.query(Message).filter(Message.channel_id == channel_id).order_by(Message.created_at.desc(), Message.id.desc()).limit(50).all()
    return [{"id": m.id, "role": m.role, "author": m.author, "source": m.source, "content": m.content,
             "created_at": m.created_at.isoformat()} for m in reversed(rows)]


@router.get("/overview")
def overview(user: User = Depends(current_user), db: Session = Depends(get_db)):
    ids = accessible_channel_ids(db, user)
    if not ids:
        return {"channels": 0, "tasks": 0, "open_tasks": 0, "overdue": 0, "memories": 0, "messages": 0,
                "ai_mode": "claude" if settings.llm_configured else "demo", "slack_enabled": settings.slack_configured}
    tasks = db.query(Task).filter(Task.channel_id.in_(ids)).all()
    today = date.today().isoformat()
    return {
        "channels": len(ids),
        "tasks": len(tasks),
        "open_tasks": sum(t.status != "Done" for t in tasks),
        "overdue": sum(1 for t in tasks if t.due_date and t.due_date < today and t.status != "Done"),
        "memories": db.query(func.count(ChannelMemory.id)).filter(ChannelMemory.channel_id.in_(ids)).scalar(),
        "messages": db.query(func.count(Message.id)).filter(Message.channel_id.in_(ids)).scalar(),
        "ai_mode": "claude" if settings.llm_configured else "demo",
        "slack_enabled": settings.slack_configured,
    }
