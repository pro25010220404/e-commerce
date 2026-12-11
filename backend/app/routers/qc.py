from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..core.context import get_client_ip, get_request_id
from ..core.errors import AppError
from ..core.permissions import ensure_merchant_access
from ..core.security import get_current_user
from ..db import get_db
from ..models import Content, User
from ..schemas import QCCheckRequest
from ..services.compliance import check_content, check_text

router = APIRouter(prefix="/api", tags=["合规质检"])


@router.post("/v1/qc/check", summary="内容合规质检")
def qc_check(
    payload: QCCheckRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """检查文案或已保存内容的合规风险。

    - 传 `text`：直接检查，结果不落库；
    - 传 `content_id`：检查标题、钩子与脚本，并把结果写入 `Content.qc`。

    示例：`{"text": "全网最低价，199 元到手"}`
    示例：`{"content_id": 12}`
    """
    has_text = payload.text is not None
    has_content = payload.content_id is not None
    if has_text == has_content:
        raise AppError(10001, "text 与 content_id 必须二选一", 400)

    if has_text:
        return check_text(payload.text or "")

    content = db.get(Content, payload.content_id)
    if content is None:
        raise AppError(30001, "内容不存在", 404)
    ensure_merchant_access(user, content.merchant_id)
    return check_content(
        db,
        content=content,
        user=user,
        request_id=get_request_id(),
        ip=get_client_ip(request),
    )
