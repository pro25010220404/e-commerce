from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..auth import authenticate, create_token, current_user

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


@router.post("/login")
def login(payload: LoginRequest):
    user = authenticate(payload.username.strip(), payload.password)
    if not user:
        raise HTTPException(401, "账号或密码不正确")
    return {
        "access_token": create_token(user["username"]),
        "token_type": "bearer",
        "user": user,
    }


@router.get("/me")
def me(user=Depends(current_user)):
    return user
