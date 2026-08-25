"""密码哈希（bcrypt 直接使用，避开 passlib 兼容坑）与 JWT 签发/校验。"""
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from .config import settings

_BCRYPT_ROUNDS = 12


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(_BCRYPT_ROUNDS)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def _encode(sub: str, token_type: str, token_version: int, expires_delta: timedelta) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": sub,
        "typ": token_type,
        "ver": token_version,
        "iat": now,
        "exp": now + expires_delta,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_access_token(user_id: int, token_version: int) -> str:
    return _encode(str(user_id), "access", token_version, timedelta(minutes=settings.access_token_minutes))


def create_refresh_token(user_id: int, token_version: int) -> str:
    return _encode(str(user_id), "refresh", token_version, timedelta(days=settings.refresh_token_days))


def decode_token(token: str) -> dict:
    """解析并校验 token；失败抛 jwt 异常（由调用方转 HTTP 401）。"""
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
