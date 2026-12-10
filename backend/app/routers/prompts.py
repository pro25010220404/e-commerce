"""提示词版本管理接口（/api/v1/system/prompts）。

同一 ``name`` 只允许一个 ``active`` 版本：POST 新版本会自动停用同名旧版本，
PATCH 把某个版本设为 active 时也会停用同名其他版本。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from ..core.context import get_client_ip, get_request_id
from ..core.permissions import require_roles
from ..core.security import get_current_user
from ..db import get_db
from ..models import User
from ..schemas import PromptCreate, PromptUpdate
from ..services.prompts import create_prompt, list_prompts, prompt_dict, update_prompt

v1_router = APIRouter(prefix="/api/v1/system/prompts", tags=["system-prompts"])


@v1_router.get("", summary="提示词版本列表")
def list_prompt_templates(
    name: str | None = Query(None, description="按提示词名称过滤"),
    category: str | None = Query(None, description="按分类过滤"),
    status: str | None = Query(None, description="active / inactive"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """按名称、版本倒序返回提示词；可按 name/category/status 过滤。

    请求示例：GET /api/v1/system/prompts?name=script.generate&status=active
    """
    prompts = list_prompts(db, name=name, category=category, status=status)
    return {"count": len(prompts), "items": [prompt_dict(prompt) for prompt in prompts]}


@v1_router.post("", status_code=201, summary="新增提示词版本")
def create_prompt_template(
    payload: PromptCreate,
    request: Request,
    user: User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    """新增版本并自动设为同名唯一 active；name+version 重复返回 409。

    请求示例：
    {"name": "script.generate", "version": 5, "category": "script",
     "content": "你是抖音家居内容编导……", "eval_score": 0.81}
    """
    prompt = create_prompt(
        db,
        name=payload.name,
        version=payload.version,
        category=payload.category,
        content=payload.content,
        eval_score=payload.eval_score,
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return {"message": "提示词已创建", "prompt": prompt_dict(prompt)}


@v1_router.patch("/{prompt_id}", summary="更新提示词版本")
def update_prompt_template(
    prompt_id: int,
    payload: PromptUpdate,
    request: Request,
    user: User = Depends(require_roles("operator")),
    db: Session = Depends(get_db),
):
    """局部更新；status=active 时自动停用同 name 的其他版本。

    请求示例：PATCH /api/v1/system/prompts/3  {"status": "active", "eval_score": 0.86}
    """
    prompt = update_prompt(
        db,
        prompt_id=prompt_id,
        data=payload.model_dump(exclude_unset=True),
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
    return {"message": "提示词已更新", "prompt": prompt_dict(prompt)}
