from fastapi import Depends

from ..models import User
from .errors import AppError
from .security import get_current_user

INTERNAL_ROLES = {"admin", "operator", "editor", "clipper", "host"}


def require_roles(*roles: str):
    """角色依赖矩阵：

    - admin：全部
    - operator：merchants/products/knowledge/reviews/insights/selling_points/reports 读写；contents 只读
    - editor：contents/scripts/selling_points/insights 读写；publish 可创建
    - clipper：live/clips/assets 读写
    - host：live 只读、clips 可复看
    """

    allowed = set(roles) | {"admin"}

    def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed:
            raise AppError(20002, "无权限执行该操作", 403)
        return user

    return dependency


def ensure_merchant_access(user: User, merchant_id: int | None) -> int:
    """内部角色默认全商家可见，但业务查询必须显式带 merchant_id。"""
    if merchant_id is None:
        raise AppError(10001, "缺少商家 ID", 400)
    if user.role not in INTERNAL_ROLES:
        raise AppError(20002, "无权限访问该商家", 403)
    return merchant_id
