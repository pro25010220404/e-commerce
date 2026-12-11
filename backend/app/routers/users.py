from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core.errors import AppError
from ..core.security import create_access_token, get_current_user, verify_password
from ..db import get_db
from ..models import User

v1_router = APIRouter(prefix="/api/v1/auth", tags=["认证"])
legacy_router = APIRouter(prefix="/api/auth", tags=["旧版接口·认证"], include_in_schema=False)

ROLE_LABELS = {
    "admin": "管理员",
    "operator": "运营",
    "editor": "编导",
    "clipper": "剪辑",
    "host": "主播",
}


class LoginRequest(BaseModel):
    username: str
    password: str


def public_user(user: User) -> dict:
    return {"username": user.username, "name": user.name, "role": ROLE_LABELS.get(user.role, user.role)}


@legacy_router.post("/login", summary="登录（旧版）")
@v1_router.post("/login", summary="登录")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == payload.username.strip()).first()
    if user is None or user.status != "active" or not verify_password(payload.password, user.password_hash):
        raise AppError(20001, "账号或密码不正确", 401)
    return {
        "access_token": create_access_token(user),
        "token_type": "bearer",
        "user": public_user(user),
    }


@legacy_router.get("/me", summary="当前用户（旧版）")
@v1_router.get("/me", summary="当前用户")
def me(user: User = Depends(get_current_user)):
    return public_user(user)
