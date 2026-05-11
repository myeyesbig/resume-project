from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlmodel import Session, select

from resume_agent_platform.storage.database import User

pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
SECRET_KEY = os.getenv("APP_SECRET_KEY", "resume-agent-platform-dev-secret")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "720"))
ALLOW_ADMIN_SIGNUP = os.getenv("ALLOW_ADMIN_SIGNUP", "true").lower() == "true"


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return pwd_context.verify(password, hashed_password)


def create_access_token(user: User) -> str:
    expire_at = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "exp": expire_at,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])


def register_user(
    session: Session,
    username: str,
    password: str,
    display_name: str,
    default_city: str,
    requested_role: str = "user",
) -> User:
    existing = session.exec(select(User).where(User.username == username)).first()
    if existing is not None:
        raise ValueError("用户名已存在")

    first_user = session.exec(select(User)).first() is None
    normalized_role = requested_role if requested_role in {"admin", "user"} else "user"
    resolved_role = "admin" if first_user else normalized_role
    if resolved_role == "admin" and not first_user and not ALLOW_ADMIN_SIGNUP:
        resolved_role = "user"
    user = User(
        username=username,
        password_hash=hash_password(password),
        role=resolved_role,
        display_name=display_name or username,
        default_city=default_city or "上海",
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def authenticate_user(session: Session, username: str, password: str) -> User | None:
    user = session.exec(select(User).where(User.username == username)).first()
    if user is None:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


def resolve_user_from_token(session: Session, token: str) -> User:
    try:
        payload = decode_access_token(token)
    except JWTError as exc:
        raise ValueError("无效令牌") from exc
    user_id = payload.get("sub")
    if user_id is None:
        raise ValueError("令牌缺少用户标识")
    user = session.get(User, int(user_id))
    if user is None:
        raise ValueError("用户不存在")
    return user
