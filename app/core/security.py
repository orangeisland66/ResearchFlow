"""可撤销的 opaque token：客户端持有随机值，数据库仅保存 SHA256。"""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import AppError
from app.models import AuthToken, User

bearer = HTTPBearer(auto_error=False)


def password_hash(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
    return f"scrypt${salt}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    _, salt, _ = stored.split("$")
    return hmac.compare_digest(password_hash(password, salt), stored)


def token_hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def issue_token(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(
        AuthToken(
            token_hash=token_hash(token),
            user_id=user.id,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=get_settings().token_ttl_hours),
        )
    )
    db.commit()
    return token


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise AppError(401, "请先登录")
    token = db.get(AuthToken, token_hash(credentials.credentials))
    if token is None or token.expires_at.replace(tzinfo=timezone.utc) <= datetime.now(timezone.utc):
        raise AppError(401, "登录已失效")
    user = db.scalar(select(User).where(User.id == token.user_id))
    if user is None:
        raise AppError(401, "登录已失效")
    return user
