"""提示词版本管理。

同一 ``name`` 只允许一个 ``active`` 版本：新增版本时自动停用旧 active，
PATCH 把某版本设为 active 时也会停用同名的其他 active 版本。
"""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from ..core.audit import record
from ..core.errors import AppError
from ..models import PromptTemplate, User

logger = logging.getLogger(__name__)

VALID_STATUS = {"active", "inactive"}


def prompt_dict(prompt: PromptTemplate) -> dict[str, Any]:
    return {
        "id": prompt.id,
        "name": prompt.name,
        "version": prompt.version,
        "category": prompt.category,
        "content": prompt.content,
        "eval_score": prompt.eval_score,
        "status": prompt.status,
        "created_at": prompt.created_at.isoformat() if prompt.created_at else None,
    }


def _snapshot(prompt: PromptTemplate) -> dict[str, Any]:
    return {
        "name": prompt.name,
        "version": prompt.version,
        "category": prompt.category,
        "content": prompt.content,
        "eval_score": prompt.eval_score,
        "status": prompt.status,
    }


def list_prompts(
    db: Session,
    *,
    name: str | None = None,
    category: str | None = None,
    status: str | None = None,
) -> list[PromptTemplate]:
    query = db.query(PromptTemplate)
    if name:
        query = query.filter(PromptTemplate.name == name.strip())
    if category:
        query = query.filter(PromptTemplate.category == category.strip())
    if status:
        if status not in VALID_STATUS:
            raise AppError(10001, "status 只能是 active 或 inactive", 400)
        query = query.filter(PromptTemplate.status == status)
    return query.order_by(PromptTemplate.name.asc(), PromptTemplate.version.desc()).all()


def _get_prompt(db: Session, prompt_id: int) -> PromptTemplate:
    prompt = db.get(PromptTemplate, prompt_id)
    if prompt is None:
        raise AppError(30001, "提示词不存在", 404)
    return prompt


def _ensure_version_free(
    db: Session,
    *,
    name: str,
    version: int,
    exclude_id: int | None = None,
) -> None:
    query = db.query(PromptTemplate).filter(
        PromptTemplate.name == name,
        PromptTemplate.version == version,
    )
    if exclude_id is not None:
        query = query.filter(PromptTemplate.id != exclude_id)
    if query.first() is not None:
        raise AppError(409, f"提示词 {name} 的版本 {version} 已存在", 409)


def _deactivate_other_active(
    db: Session,
    *,
    name: str,
    exclude_id: int | None = None,
) -> None:
    query = db.query(PromptTemplate).filter(
        PromptTemplate.name == name,
        PromptTemplate.status == "active",
    )
    if exclude_id is not None:
        query = query.filter(PromptTemplate.id != exclude_id)
    query.update({PromptTemplate.status: "inactive"}, synchronize_session=False)


def create_prompt(
    db: Session,
    *,
    name: str,
    version: int,
    category: str,
    content: str,
    eval_score: float | None,
    user: User,
    request_id: str = "",
    ip: str = "",
) -> PromptTemplate:
    """新增提示词版本并设为唯一 active。"""
    clean_name = name.strip()
    if not clean_name:
        raise AppError(10001, "提示词名称不能为空", 400)
    if not content.strip():
        raise AppError(10001, "提示词内容不能为空", 400)
    _ensure_version_free(db, name=clean_name, version=version)

    _deactivate_other_active(db, name=clean_name)
    prompt = PromptTemplate(
        name=clean_name,
        version=version,
        category=(category or "").strip(),
        content=content,
        eval_score=eval_score,
        status="active",
    )
    db.add(prompt)
    db.flush()
    record(
        db,
        user,
        "CREATE",
        "prompt",
        prompt.id,
        after=_snapshot(prompt),
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    db.refresh(prompt)
    logger.info(
        "提示词创建, prompt_id=%s, name=%s, version=%s",
        prompt.id,
        prompt.name,
        prompt.version,
    )
    return prompt


def update_prompt(
    db: Session,
    *,
    prompt_id: int,
    data: dict[str, Any],
    user: User,
    request_id: str = "",
    ip: str = "",
) -> PromptTemplate:
    """局部更新提示词；切换到 active 时保证同名只有一个 active。"""
    prompt = _get_prompt(db, prompt_id)
    before = _snapshot(prompt)

    new_name = str(data["name"]).strip() if "name" in data else prompt.name
    if not new_name:
        raise AppError(10001, "提示词名称不能为空", 400)
    new_version = int(data["version"]) if "version" in data else prompt.version
    new_status = data.get("status", prompt.status)
    if new_status not in VALID_STATUS:
        raise AppError(10001, "status 只能是 active 或 inactive", 400)
    if "content" in data and not str(data["content"]).strip():
        raise AppError(10001, "提示词内容不能为空", 400)

    if new_name != prompt.name or new_version != prompt.version:
        _ensure_version_free(
            db,
            name=new_name,
            version=new_version,
            exclude_id=prompt.id,
        )

    if new_status == "active":
        _deactivate_other_active(db, name=new_name, exclude_id=prompt.id)

    prompt.name = new_name
    prompt.version = new_version
    if "category" in data:
        prompt.category = str(data["category"] or "").strip()
    if "content" in data:
        prompt.content = data["content"]
    if "eval_score" in data:
        prompt.eval_score = data["eval_score"]
    prompt.status = new_status

    after = _snapshot(prompt)
    changed = [key for key in after if before.get(key) != after.get(key)]
    record(
        db,
        user,
        "UPDATE",
        "prompt",
        prompt.id,
        before={key: before[key] for key in changed},
        after={key: after[key] for key in changed},
        request_id=request_id,
        ip=ip,
    )
    db.commit()
    db.refresh(prompt)
    logger.info(
        "提示词更新, prompt_id=%s, name=%s, version=%s, status=%s, changed=%s",
        prompt.id,
        prompt.name,
        prompt.version,
        prompt.status,
        changed,
    )
    return prompt
