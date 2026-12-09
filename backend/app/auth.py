import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

SECRET = os.getenv("AUTH_SECRET", "yanxuan-demo-secret-2026")
TOKEN_TTL = 60 * 60 * 24  # 24h

USERS: dict[str, dict[str, Any]] = {
    "admin": {
        "password": "yanxuan2026",
        "username": "admin",
        "name": "项目负责人",
        "role": "管理员",
    },
    "operator": {
        "password": "operator2026",
        "username": "operator",
        "name": "商家运营",
        "role": "运营",
    },
}

bearer = HTTPBearer(auto_error=False)


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(raw: str) -> bytes:
    pad = "=" * (-len(raw) % 4)
    return base64.urlsafe_b64decode(raw + pad)


def create_token(username: str) -> str:
    payload = {"sub": username, "exp": int(time.time()) + TOKEN_TTL}
    body = _b64e(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64e(hmac.new(SECRET.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest())
    return f"{body}.{sig}"


def decode_token(token: str) -> dict[str, Any] | None:
    try:
        body, sig = token.split(".", 1)
        expected = _b64e(hmac.new(SECRET.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expected):
            return None
        payload = json.loads(_b64d(body))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        if payload.get("sub") not in USERS:
            return None
        return payload
    except Exception:
        return None


def validate_token(token: str) -> bool:
    return decode_token(token) is not None


def authenticate(username: str, password: str) -> dict[str, Any] | None:
    user = USERS.get(username)
    if not user or not hmac.compare_digest(str(user["password"]), password):
        return None
    return {"username": user["username"], "name": user["name"], "role": user["role"]}


def public_user(username: str) -> dict[str, Any]:
    user = USERS[username]
    return {"username": user["username"], "name": user["name"], "role": user["role"]}


def current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict[str, Any]:
    if cred is None or not cred.credentials:
        raise HTTPException(401, "未登录或登录已过期")
    payload = decode_token(cred.credentials)
    if not payload:
        raise HTTPException(401, "未登录或登录已过期")
    return public_user(str(payload["sub"]))
