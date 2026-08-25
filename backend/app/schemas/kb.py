"""知识库管理相关请求/响应模型。"""
import json
from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class DocumentOut(BaseModel):
    id: int
    filename: str
    file_type: str
    file_size: int
    status: str  # pending/processing/ready/failed
    error_message: str | None = None
    chunk_count: int
    total_chars: int
    parser_info: dict | None = None
    created_at: datetime

    model_config = {"from_attributes": True}

    @field_validator("parser_info", mode="before")
    @classmethod
    def _parse_parser_info(cls, v):
        """ORM 中为 JSON 字符串，自动解析为 dict。"""
        if isinstance(v, str):
            try:
                return json.loads(v)
            except json.JSONDecodeError:
                return None
        return v


class ChunkOut(BaseModel):
    id: int
    seq: int
    content: str
    char_count: int
    metadata: dict | None = None  # 由 metadata_json 解析


class SettingsOut(BaseModel):
    embedding_model: str
    embedding_provider: str
    rerank_enabled: bool
    min_score_threshold: float
    kb_version: int
    chunk_size: int
    vector_top_k: int
    final_top_k: int
    llm_model: str


class SettingsUpdate(BaseModel):
    rerank_enabled: bool | None = None
    min_score_threshold: float | None = Field(default=None, ge=0, le=1)


class StatsOut(BaseModel):
    document_count: int
    ready_document_count: int
    chunk_count: int
    total_chars: int
    total_users: int
    total_sessions: int
    total_questions: int
    qa_last_7_days: int
    retrieval_count: int
    cache_hit_rate: float | None = None
    avg_latency_ms: float | None = None
    kb_version: int
