"""FastAPI 依赖注入：认证与权限控制。

get_current_user           -> 已登录用户（改密/登出/me 等端点用，不拦截 must_change_password）
require_password_changed   -> 已登录且已完成强制改密（sessions/chat 用）
require_admin              -> 管理员（知识库管理端点用）
"""
import logging
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.db import get_db
from ..core.models import User
from ..core.security import decode_token

logger = logging.getLogger(__name__)

bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized(detail: str = "登录状态无效或已过期") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    if credentials is None or not credentials.credentials:
        raise _unauthorized()
    try:
        payload = decode_token(credentials.credentials)
    except jwt.ExpiredSignatureError:
        raise _unauthorized("登录已过期")
    except jwt.PyJWTError:
        raise _unauthorized()

    if payload.get("typ") != "access":
        raise _unauthorized()

    user_id = int(payload.get("sub", 0))
    user = await db.get(User, user_id)
    if user is None:
        raise _unauthorized()
    if user.status != "active":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="账号已被禁用")
    if payload.get("ver") != user.token_version:
        raise _unauthorized("登录状态已失效，请重新登录")
    return user


async def require_password_changed(user: Annotated[User, Depends(get_current_user)]) -> User:
    """除改密/登出/me 外的业务端点需已完成强制改密。"""
    if user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "PASSWORD_CHANGE_REQUIRED", "message": "首次登录须先修改密码"},
        )
    return user


async def require_admin(user: Annotated[User, Depends(require_password_changed)]) -> User:
    if not user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "FORBIDDEN", "message": "无权限访问"},
        )
    return user


# 供路由使用的类型别名
CurrentUser = Annotated[User, Depends(get_current_user)]
NormalUser = Annotated[User, Depends(require_password_changed)]
AdminUser = Annotated[User, Depends(require_admin)]
DbSession = Annotated[AsyncSession, Depends(get_db)]
