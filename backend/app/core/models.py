"""ORM 模型：users / chat_sessions / chat_messages / kb_documents / kb_chunks /
kb_cache / kb_retrieval_logs / app_settings。时间戳统一存 UTC naive。"""
from datetime import datetime, timezone

from sqlalchemy import (JSON, BigInteger, Boolean, DateTime, ForeignKey, Index,
                        Integer, String, Text, UniqueConstraint)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class User(Base):
    """用户表：密码哈希（bcrypt）、admin 标记、token_version 用于服务端吊销。"""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="active", nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class ChatSession(Base):
    """会话表：message_count 供 seq 分配，summary 为超长历史压缩摘要。"""
    __tablename__ = "chat_sessions"
    __table_args__ = (
        Index("ix_sessions_user_lastmsg", "user_id", "last_message_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    title: Mapped[str] = mapped_column(String(200), default="新会话", nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)  # 历史摘要（压缩后）
    message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_message_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class ChatMessage(Base):
    """消息表：seq 会话内单调递增，citations_json 存引用卡片。"""
    __tablename__ = "chat_messages"
    __table_args__ = (
        Index("ix_messages_session_seq", "session_id", "seq"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(Integer, ForeignKey("chat_sessions.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # user | assistant
    content: Mapped[str] = mapped_column(Text, nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)  # 会话内单调递增，防同秒乱序
    citations_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # assistant 专用引用卡片
    feedback: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1 赞 / -1 踩 / NULL 无
    feedback_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    model: Mapped[str | None] = mapped_column(String(50), nullable=True)
    token_in: Mapped[int | None] = mapped_column(Integer, nullable=True)
    token_out: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class KbDocument(Base):
    """知识库文档表：sha256 去重，stored_name 为 uuid 落盘名，status=pending|processing|ready|failed。"""
    __tablename__ = "kb_documents"
    __table_args__ = (
        Index("ix_documents_status", "status"),
        Index("ix_documents_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)  # 原始文件名（含中文）
    stored_name: Mapped[str] = mapped_column(String(255), nullable=False)  # uuid 落盘名
    file_type: Mapped[str] = mapped_column(String(20), nullable=False)  # pdf/docx/xlsx/xls/csv/md/txt
    file_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_chars: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    parser_info: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON: pages/sheets/rows
    created_by: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class KbChunk(Base):
    """分块表：content 为事实源，chroma_id 与向量检索一一对应。"""
    __tablename__ = "kb_chunks"
    __table_args__ = (
        Index("ix_chunks_doc_seq", "document_id", "seq"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(Integer, ForeignKey("kb_documents.id", ondelete="CASCADE"), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)  # 文档内块顺序
    content: Mapped[str] = mapped_column(Text, nullable=False)  # 块原文（事实源）
    char_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    chroma_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)  # 与 Chroma 向量 id 一一对应
    metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON: source_type/sheet/row_range/product_name/page


class KbCache(Base):
    __tablename__ = "kb_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cache_key: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    result_json: Mapped[str] = mapped_column(Text, nullable=False)  # [{"chunk_id":..,"score":..}]
    hit_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    last_hit_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class KbRetrievalLog(Base):
    __tablename__ = "kb_retrieval_logs"
    __table_args__ = (
        Index("ix_retrieval_created", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    kb_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    final_chunk_ids: Mapped[str] = mapped_column(Text, nullable=False)  # JSON 数组
    top_score: Mapped[float] = mapped_column(nullable=True)
    rerank_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)
