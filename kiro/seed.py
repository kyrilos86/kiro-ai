"""Idempotent seeding: optional bootstrap admin from env, and a public demo workspace."""
import logging
import secrets
from datetime import date, timedelta

from sqlalchemy.orm import Session

from .config import settings
from .models import User, Channel, ChannelMember, ChannelMemory, Task, Message
from .security import hash_password

log = logging.getLogger("kiro.seed")
DEMO_ADMIN_EMAIL = "admin@kiro.demo"
DEMO_MEMBER_EMAIL = "sam@kiro.demo"


def bootstrap_admin(db: Session) -> None:
    if not (settings.admin_email and settings.admin_password):
        return
    if not db.query(User).filter(User.email == settings.admin_email).first():
        db.add(User(email=settings.admin_email, name="Admin", role="admin",
                    password_hash=hash_password(settings.admin_password)))
        db.commit()
        log.info("Created bootstrap admin %s", settings.admin_email)


def _user(db: Session, email: str, name: str, role: str) -> User:
    u = db.query(User).filter(User.email == email).first()
    if not u:
        # Random password: demo accounts can only be entered through the demo button, never by password.
        u = User(email=email, name=name, role=role, is_demo=True, password_hash=hash_password(secrets.token_urlsafe(24)))
        db.add(u); db.commit()
    return u


def seed_demo(db: Session) -> None:
    if db.query(Channel).filter(Channel.name == "#eng-ops").first():
        _user(db, DEMO_ADMIN_EMAIL, "Alex (Admin)", "admin")
        _user(db, DEMO_MEMBER_EMAIL, "Sam (Member)", "member")
        return
    admin = _user(db, DEMO_ADMIN_EMAIL, "Alex (Admin)", "admin")
    member = _user(db, DEMO_MEMBER_EMAIL, "Sam (Member)", "member")
    chans = {}
    for name in ("#general", "#eng-ops", "#support", "#launch", "#support-leads"):
        c = db.query(Channel).filter(Channel.name == name).first() or Channel(name=name)
        db.add(c); db.commit(); chans[name] = c
    # Sam is NOT in #support-leads: that channel demonstrates access control.
    for name, c in chans.items():
        db.add(ChannelMember(channel_id=c.id, user_id=admin.id))
        if name != "#support-leads":
            db.add(ChannelMember(channel_id=c.id, user_id=member.id))
    facts = {
        "#eng-ops": ["The launch review is every Friday at 10 AM.",
                     "Decision: we ship v2 only if p95 latency stays under 400 ms for 48 hours.",
                     "On-call rotation changes every Monday; the handoff note goes in this channel."],
        "#support": ["Refund requests over $200 need approval from a support lead.",
                     "First response target is 2 business hours for paid plans."],
        "#launch": ["The launch date is January 12. Marketing freezes copy on January 5."],
        "#support-leads": ["Q1 escalation budget is $5,000. Only support leads may approve exceptions.",
                           "Performance reviews for the support team are due on January 20."],
    }
    for name, items in facts.items():
        for f in items:
            db.add(ChannelMemory(channel_id=chans[name].id, fact=f, created_by=admin.id))
    today = date.today()
    tasks = [("#eng-ops", "Publish the latency dashboard", "Sam", today + timedelta(days=3), "In progress"),
             ("#eng-ops", "Write the rollback runbook", "Alex", today - timedelta(days=2), "Blocked"),
             ("#launch", "Finalize launch email copy", "Sam", today + timedelta(days=10), "In progress"),
             ("#support", "Update the refund macro", "Priya", today - timedelta(days=5), "Done")]
    for ch, title, owner, due, status in tasks:
        db.add(Task(channel_id=chans[ch].id, title=title, owner=owner, due_date=due.isoformat(), status=status, created_by=admin.id))
    db.add(Message(channel_id=chans["#eng-ops"].id, user_id=member.id, role="user", author="Sam (Member)", source="web",
                   content="Are we still on track for Friday's launch review?"))
    db.add(Message(channel_id=chans["#eng-ops"].id, role="assistant", author="KIRO", source="web",
                   content="[DEMO MODE: no AI model was called] From #eng-ops memory:\n- The launch review is every Friday at 10 AM."))
    db.commit()
