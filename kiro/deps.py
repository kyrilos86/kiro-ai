from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .db import get_db
from .models import User, Channel, ChannelMember
from .security import COOKIE_NAME, decode_token


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    uid = decode_token(token) if token else None
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(401, "Not authenticated")
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Admin access required")
    return user


def accessible_channel_ids(db: Session, user: User) -> list[int]:
    if user.role == "admin":
        return [c.id for c in db.query(Channel.id).all()]
    return [m.channel_id for m in db.query(ChannelMember.channel_id).filter(ChannelMember.user_id == user.id)]


def get_channel_for(db: Session, user: User, channel_id: int) -> Channel:
    """Return the channel if the user may see it. Otherwise 404 (never reveal that it exists)."""
    ch = db.get(Channel, channel_id)
    if not ch:
        raise HTTPException(404, "Channel not found")
    if user.role != "admin":
        is_member = db.query(ChannelMember).filter_by(channel_id=channel_id, user_id=user.id).first()
        if not is_member:
            raise HTTPException(404, "Channel not found")
    return ch
