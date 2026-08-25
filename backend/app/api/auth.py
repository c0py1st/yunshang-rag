"""认证 API：注册 / 登录 / 刷新 / 登出 / 修改密码 / 当前用户。"""
import logging

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from ..core.config import settings
from ..core.deps import CurrentUser, DbSession
from ..core.models import User
from ..core.security import (create_access_token, create_refresh_token,
                             decode_token, hash_password, verify_password)
from ..schemas.auth import (ChangePasswordRequest, LoginRequest, LoginResponse,
                            RefreshRequest, RegisterRequest, TokenPair, UserOut)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])


def _issue_tokens(user: User) -> TokenPair:
    return TokenPair(
        access_token=create_access_token(user.id, user.token_version),
        refresh_token=create_refresh_token(user.id, user.token_version),
    )


@router.post("/register", response_model=LoginResponse, summary="注册普通用户")
async def register(body: RegisterRequest, db: DbSession):
    """注册普通用户：用户名唯一校验，注册成功即返回 token。"""
    if not settings.allow_register:
        raise HTTPException(status_code=403, detail={"code": "REGISTER_DISABLED", "message": "注册功能已关闭"})
    exists = await db.scalar(select(User).where(User.username == body.username))
    if exists:
        raise HTTPException(status_code=409, detail={"code": "USERNAME_TAKEN", "message": "用户名已存在"})
    user = User(username=body.username, password_hash=hash_password(body.password), is_admin=False)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    logger.info("新用户注册: %s", body.username)
    return LoginResponse(**_issue_tokens(user).model_dump(), user=UserOut.model_validate(user))


@router.post("/login", response_model=LoginResponse, summary="登录")
async def login(body: LoginRequest, db: DbSession):
    """登录：校验密码与账号状态（统一错误提示不暴露用户名是否存在）。"""
    user = await db.scalar(select(User).where(User.username == body.username))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail={"code": "BAD_CREDENTIALS", "message": "用户名或密码错误"})
    if user.status != "active":
        raise HTTPException(status_code=403, detail={"code": "ACCOUNT_DISABLED", "message": "账号已被禁用"})
    from ..core.models import utcnow
    user.last_login_at = utcnow()
    await db.commit()
    logger.info("用户登录: %s", body.username)
    return LoginResponse(**_issue_tokens(user).model_dump(), user=UserOut.model_validate(user))


@router.post("/refresh", response_model=TokenPair, summary="刷新令牌（轮换）")
async def refresh(body: RefreshRequest, db: DbSession):
    """刷新令牌：校验 typ=refresh 与 token_version，改密/登出后旧令牌全部失效。"""
    try:
        payload = decode_token(body.refresh_token)
    except Exception:
        raise HTTPException(status_code=401, detail={"code": "BAD_REFRESH", "message": "刷新令牌无效"})
    if payload.get("typ") != "refresh":
        raise HTTPException(status_code=401, detail={"code": "BAD_REFRESH", "message": "刷新令牌无效"})
    user = await db.get(User, int(payload.get("sub", 0)))
    if user is None or user.status != "active":
        raise HTTPException(status_code=401, detail={"code": "BAD_REFRESH", "message": "用户不存在或已禁用"})
    if payload.get("ver") != user.token_version:
        # token_version 不匹配：改密/登出后旧 refresh 全部失效（轮换即单次有效）
        raise HTTPException(status_code=401, detail={"code": "REFRESH_EXPIRED", "message": "登录状态已失效，请重新登录"})
    return _issue_tokens(user)


@router.post("/logout", summary="登出（使旧 refresh 失效）")
async def logout(user: CurrentUser, db: DbSession):
    """登出：token_version+1 使该用户全部旧令牌失效（服务端无状态吊销）。"""
    user.token_version += 1
    await db.commit()
    return {"ok": True}


@router.post("/change-password", summary="修改密码")
async def change_password(body: ChangePasswordRequest, user: CurrentUser, db: DbSession):
    """修改密码：验证原密码 -> 重新哈希 -> 清强制改密标记 -> 令牌全部失效。"""
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(status_code=400, detail={"code": "WRONG_PASSWORD", "message": "原密码错误"})
    if body.old_password == body.new_password:
        raise HTTPException(status_code=400, detail={"code": "SAME_PASSWORD", "message": "新密码不能与原密码相同"})
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    user.token_version += 1  # 旧 token 全部失效
    await db.commit()
    logger.info("用户修改密码: %s", user.username)
    return {"ok": True}


@router.get("/me", response_model=UserOut, summary="当前用户信息")
async def me(user: CurrentUser):
    return UserOut.model_validate(user)
