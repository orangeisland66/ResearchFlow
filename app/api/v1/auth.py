from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import AppError
from app.core.security import (
    bearer,
    current_user,
    issue_token,
    password_hash,
    token_hash,
    verify_password,
)
from app.models import AuthToken, User
from app.schemas.auth import Credentials
from app.schemas.common import ok

router = APIRouter()


@router.post("/auth/register", tags=["Auth"])
def register(body: Credentials, db: Session = Depends(get_db)):
    if not get_settings().allow_registration:
        raise AppError(403, "注册已关闭")
    user = User(email=body.email, password_hash=password_hash(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(409, "邮箱已注册") from None
    return ok({"access_token": issue_token(db, user), "token_type": "bearer"})


@router.post("/auth/login", tags=["Auth"])
def login(body: Credentials, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email))
    if user is None or not verify_password(body.password, user.password_hash):
        raise AppError(401, "邮箱或密码错误")
    return ok({"access_token": issue_token(db, user), "token_type": "bearer"})


@router.post("/auth/logout", tags=["Auth"])
def logout(user=Depends(current_user), credentials=Depends(bearer), db: Session = Depends(get_db)):
    db.delete(db.get(AuthToken, token_hash(credentials.credentials)))
    db.commit()
    return ok()


@router.get("/auth/me", tags=["Auth"])
def me(user=Depends(current_user)):
    return ok({"id": str(user.id), "email": user.email})
