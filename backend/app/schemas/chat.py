"""会话与问答相关请求/响应模型。"""
from datetime import datetime

from pydantic import BaseModel, Field


class SessionCreate(BaseModel):
    title: str | None = None


class SessionUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class SessionOut(BaseModel):
    id: int
    user_id: int
    title: str
    message_count: int
    last_message_at: datetime
    created_at: datetime

    model_config = {"from_attributes": True}


class ChatRequest(BaseModel):
    session_id: int | None = None  # None -> 自动新建会话
    message: str = Field(min_length=1, max_length=4000)
    use_cache: bool = True


class FeedbackRequest(BaseModel):
    feedback: int = Field(ge=-1, le=1, description="1 赞 / -1 踩 / 0 取消")
