import re
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_user
from ..models import User
from ..security import COOKIE_NAME, create_token, hash_password, limiter, verify_password

router = APIRouter(prefix="/api")
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]+$")


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class SignupIn(LoginIn):
    name: str = Field(min_length=1, max_length=120)


class DemoIn(BaseModel):
    role: str = "member"


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "name": u.name, "role": u.role, "is_demo": bool(u.is_demo)}


def _set_cookie(response: Response, user: User) -> None:
    response.set_cookie(
        COOKIE_NAME, create_token(user.id), httponly=True, samesite="lax",
        secure=settings.cookie_secure, max_age=settings.token_ttl_minutes * 60, path="/",
    )


def _ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("/config")
def public_config():
    return {"allow_signup": settings.allow_signup, "enable_demo": settings.enable_demo,
            "ai_mode": "claude" if settings.llm_configured else "demo",
            "slack_enabled": settings.slack_configured}


@router.post("/auth/login")
def login(data: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    limiter.check("login:" + _ip(request), settings.login_rate_per_minute)
    user = db.query(User).filter(User.email == data.email.strip().lower()).first()
    if not user or not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    _set_cookie(response, user)
    return user_out(user)


@router.post("/auth/signup")
def signup(data: SignupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if not settings.allow_signup:
        raise HTTPException(403, "Self-service sign-up is disabled. Ask an admin to create your account.")
    limiter.check("signup:" + _ip(request), settings.login_rate_per_minute)
    email = data.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email address")
    if len(data.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "An account with this email already exists")
    user = User(email=email, name=data.name.strip(), password_hash=hash_password(data.password), role="member")
    db.add(user); db.commit()
    _set_cookie(response, user)
    return user_out(user)


@router.post("/auth/demo")
def demo_login(data: DemoIn, request: Request, response: Response, db: Session = Depends(get_db)):
    if not settings.enable_demo:
        raise HTTPException(404, "Demo mode is disabled")
    limiter.check("login:" + _ip(request), settings.login_rate_per_minute)
    from ..seed import DEMO_ADMIN_EMAIL, DEMO_MEMBER_EMAIL
    email = DEMO_ADMIN_EMAIL if data.role == "admin" else DEMO_MEMBER_EMAIL
    user = db.query(User).filter(User.email == email).first()
    if not user:
        raise HTTPException(503, "Demo data has not been seeded")
    _set_cookie(response, user)
    return user_out(user)


@router.post("/auth/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/auth/me")
def me(user: User = Depends(current_user)):
    return user_out(user)
