"""认证相关请求/响应模型。"""
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

PASSWORD_MIN_LEN = 8


class RegisterRequest(BaseModel):
    username: str = Field(min_length=2, max_length=50, description="用户名，2-50 字符")
    password: str = Field(min_length=PASSWORD_MIN_LEN, max_length=64, description="密码，8-64 字符，需含字母和数字")

    @field_validator("username")
    @classmethod
    def _username_charset(cls, v: str) -> str:
        if not v.strip().replace("_", "").replace("-", "").isalnum():
            raise ValueError("用户名仅支持字母、数字、下划线和连字符")
        return v.strip()

    @field_validator("password")
    @classmethod
    def _password_strength(cls, v: str) -> str:
        if not any(c.isalpha() for c in v) or not any(c.isdigit() for c in v):
            raise ValueError("密码必须同时包含字母和数字")
        return v


class LoginRequest(BaseModel):
    username: str
    password: str


class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str = Field(min_length=PASSWORD_MIN_LEN, max_length=64)

    @field_validator("new_password")
    @classmethod
    def _password_strength(cls, v: str) -> str:
        if not any(c.isalpha() for c in v) or not any(c.isdigit() for c in v):
            raise ValueError("密码必须同时包含字母和数字")
        return v


class RefreshRequest(BaseModel):
    refresh_token: str


class UserOut(BaseModel):
    id: int
    username: str
    is_admin: bool
    must_change_password: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class LoginResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserOut


class MessageOut(BaseModel):
    id: int
    session_id: int
    role: str
    content: str
    seq: int
    citations: list[dict] | None = None  # 由 citations_json 解析
    feedback: int | None = None
    model: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
