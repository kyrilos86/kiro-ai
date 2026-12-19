import re
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, require_admin, get_channel_for, accessible_channel_ids
from ..models import Channel, ChannelMember, User
from ..routers.auth import EMAIL_RE, user_out
from ..security import hash_password

router = APIRouter(prefix="/api")
NAME_RE = re.compile(r"^#[a-z0-9][a-z0-9_-]{0,78}$")


def normalise_channel_name(raw: str) -> str:
    name = raw.strip().lower().replace(" ", "-")
    if not name.startswith("#"):
        name = "#" + name
    if not NAME_RE.match(name):
        raise HTTPException(400, "Channel names use letters, numbers, - and _ (e.g. #eng-ops)")
    return name


class ChannelIn(BaseModel):
    name: str = Field(max_length=80)


class ChannelPatch(BaseModel):
    slack_channel_id: str | None = Field(default=None, max_length=40)


class MemberIn(BaseModel):
    email: str = Field(max_length=254)


class UserIn(BaseModel):
    email: str = Field(max_length=254)
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=200)
    role: str = "member"


def channel_out(db: Session, ch: Channel) -> dict:
    count = db.query(func.count(ChannelMember.id)).filter(ChannelMember.channel_id == ch.id).scalar()
    return {"id": ch.id, "name": ch.name, "slack_channel_id": ch.slack_channel_id, "member_count": count}


@router.get("/channels")
def list_channels(user: User = Depends(current_user), db: Session = Depends(get_db)):
    ids = accessible_channel_ids(db, user)
    rows = db.query(Channel).filter(Channel.id.in_(ids)).order_by(Channel.name).all() if ids else []
    return [channel_out(db, c) for c in rows]


@router.post("/channels", status_code=201)
def create_channel(data: ChannelIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    name = normalise_channel_name(data.name)
    if db.query(Channel).filter(Channel.name == name).first():
        raise HTTPException(409, "That channel already exists")
    ch = Channel(name=name)
    db.add(ch); db.commit()
    return channel_out(db, ch)


@router.patch("/channels/{channel_id}")
def update_channel(channel_id: int, data: ChannelPatch, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    ch = db.get(Channel, channel_id)
    if not ch:
        raise HTTPException(404, "Channel not found")
    slack_id = (data.slack_channel_id or "").strip() or None
    if slack_id and not re.match(r"^[CGD][A-Z0-9]{6,}$", slack_id):
        raise HTTPException(400, "A Slack channel ID looks like C0123456789")
    if slack_id and db.query(Channel).filter(Channel.slack_channel_id == slack_id, Channel.id != ch.id).first():
        raise HTTPException(409, "That Slack channel is already linked to another KIRO channel")
    ch.slack_channel_id = slack_id
    db.commit()
    return channel_out(db, ch)


@router.delete("/channels/{channel_id}")
def delete_channel(channel_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    ch = db.get(Channel, channel_id)
    if not ch:
        raise HTTPException(404, "Channel not found")
    # Explicit child deletes so this also works on SQLite without foreign-key enforcement.
    from ..models import ChannelMemory, Message, Task
    for model in (ChannelMemory, Message, Task):
        db.query(model).filter(model.channel_id == ch.id).delete()
    db.delete(ch); db.commit()
    return {"ok": True}


@router.get("/channels/{channel_id}/members")
def list_members(channel_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ch = get_channel_for(db, user, channel_id)
    rows = db.query(User).join(ChannelMember, ChannelMember.user_id == User.id).filter(ChannelMember.channel_id == ch.id).all()
    return [user_out(u) for u in rows]


@router.post("/channels/{channel_id}/members", status_code=201)
def add_member(channel_id: int, data: MemberIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    ch = db.get(Channel, channel_id)
    if not ch:
        raise HTTPException(404, "Channel not found")
    target = db.query(User).filter(User.email == data.email.strip().lower()).first()
    if not target:
        raise HTTPException(404, "No user with that email")
    if not db.query(ChannelMember).filter_by(channel_id=ch.id, user_id=target.id).first():
        db.add(ChannelMember(channel_id=ch.id, user_id=target.id)); db.commit()
    return user_out(target)


@router.delete("/channels/{channel_id}/members/{user_id}")
def remove_member(channel_id: int, user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    row = db.query(ChannelMember).filter_by(channel_id=channel_id, user_id=user_id).first()
    if not row:
        raise HTTPException(404, "Membership not found")
    db.delete(row); db.commit()
    return {"ok": True}


@router.get("/users")
def list_users(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [user_out(u) for u in db.query(User).order_by(User.email).all()]


@router.post("/users", status_code=201)
def create_user(data: UserIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    email = data.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email address")
    if data.role not in ("admin", "member"):
        raise HTTPException(400, "Role must be admin or member")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "An account with this email already exists")
    u = User(email=email, name=data.name.strip(), password_hash=hash_password(data.password), role=data.role)
    db.add(u); db.commit()
    return user_out(u)
