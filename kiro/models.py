from datetime import datetime, timezone
from sqlalchemy import (Column, Integer, String, Text, DateTime, Boolean, ForeignKey,
                        UniqueConstraint, Date)
from sqlalchemy.orm import relationship
from .db import Base


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    email = Column(String(254), unique=True, index=True, nullable=False)
    name = Column(String(120), nullable=False)
    password_hash = Column(String(300), nullable=False)
    role = Column(String(20), nullable=False, default="member")  # "admin" | "member"
    is_demo = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utcnow)


class Channel(Base):
    __tablename__ = "channels"
    id = Column(Integer, primary_key=True)
    name = Column(String(80), unique=True, index=True, nullable=False)
    slack_channel_id = Column(String(40), unique=True, nullable=True)
    created_at = Column(DateTime, default=utcnow)
    members = relationship("ChannelMember", cascade="all, delete-orphan", back_populates="channel")


class ChannelMember(Base):
    __tablename__ = "channel_members"
    __table_args__ = (UniqueConstraint("channel_id", "user_id"),)
    id = Column(Integer, primary_key=True)
    channel_id = Column(Integer, ForeignKey("channels.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    channel = relationship("Channel", back_populates="members")
    user = relationship("User")


class ChannelMemory(Base):
    __tablename__ = "channel_memories"
    id = Column(Integer, primary_key=True)
    channel_id = Column(Integer, ForeignKey("channels.id", ondelete="CASCADE"), index=True, nullable=False)
    fact = Column(Text, nullable=False)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utcnow)


class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True)
    channel_id = Column(Integer, ForeignKey("channels.id", ondelete="CASCADE"), index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    role = Column(String(20), nullable=False)       # "user" | "assistant"
    source = Column(String(10), default="web")      # "web" | "slack"
    author = Column(String(120), nullable=True)     # display name of the sender
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=utcnow, index=True)


class Task(Base):
    __tablename__ = "tasks"
    id = Column(Integer, primary_key=True)
    channel_id = Column(Integer, ForeignKey("channels.id", ondelete="CASCADE"), index=True, nullable=False)
    title = Column(String(240), nullable=False)
    owner = Column(String(120), default="Unassigned")
    status = Column(String(30), default="In progress")
    due_date = Column(String(10), nullable=True)  # ISO date
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utcnow)


class LlmUsage(Base):
    """One row per UTC day: how many real Claude calls were made (cost guard)."""
    __tablename__ = "llm_usage"
    day = Column(Date, primary_key=True)
    calls = Column(Integer, default=0, nullable=False)


class SlackEvent(Base):
    """Processed Slack event ids, so Slack retries never trigger a second reply."""
    __tablename__ = "slack_events"
    event_id = Column(String(64), primary_key=True)
    created_at = Column(DateTime, default=utcnow)
