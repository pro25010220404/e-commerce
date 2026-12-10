import json
import re
from typing import Any

from sqlalchemy.orm import Session

from ..models import AuditLog, User

SENSITIVE_KEYS = {"password", "password_hash", "phone", "mobile", "contact", "address", "id_card"}
PHONE_PATTERN = re.compile(r"1[3-9]\d{9}")


def _sanitize(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _sanitize(item)
            for key, item in value.items()
            if not any(marker in str(key).lower() for marker in SENSITIVE_KEYS)
        }
    if isinstance(value, (list, tuple)):
        return [_sanitize(item) for item in value]
    if isinstance(value, str):
        return PHONE_PATTERN.sub("1**********", value)
    return value


def record(
    db: Session,
    user: User | None,
    action: str,
    object_type: str,
    object_id: int | None = None,
    before: Any = None,
    after: Any = None,
    request_id: str = "",
    ip: str = "",
) -> AuditLog:
    """写操作审计：密码、手机号、地址等敏感字段在落库前被移除或脱敏。"""
    log = AuditLog(
        user_id=user.id if user else None,
        username=user.username if user else "",
        action=action,
        object_type=object_type,
        object_id=object_id,
        before=json.dumps(_sanitize(before), ensure_ascii=False) if before is not None else None,
        after=json.dumps(_sanitize(after), ensure_ascii=False) if after is not None else None,
        request_id=request_id,
        ip=ip,
    )
    db.add(log)
    return log
