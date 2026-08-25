/** 全局类型定义 */

export interface User {
  id: number;
  username: string;
  is_admin: boolean;
  must_change_password: boolean;
  created_at: string;
}

export interface LoginResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: User;
}

export interface ChatSession {
  id: number;
  user_id: number;
  title: string;
  message_count: number;
  last_message_at: string;
  created_at: string;
}

export interface Citation {
  idx: number;
  chunk_id: number;
  doc_id: number;
  filename: string;
  excerpt: string;
  product_name?: string | null;
  page?: number | null;
  sheet?: string | null;
  source_type?: string | null;
}

export interface ChatMessage {
  id: number;
  session_id: number;
  role: "user" | "assistant";
  content: string;
  seq: number;
  citations: Citation[] | null;
  feedback: number | null;
  model?: string | null;
  created_at: string;
}

/** 流式回答时前端内部使用的消息（含增量 content） */
export interface StreamMessage extends ChatMessage {
  streaming?: boolean;
  appended_sources?: boolean;
}

export interface KbDocument {
  id: number;
  filename: string;
  file_type: string;
  file_size: number;
  status: "pending" | "processing" | "ready" | "failed";
  error_message: string | null;
  chunk_count: number;
  total_chars: number;
  parser_info: { sheets?: string[]; rows?: number; pages?: number } | null;
  created_at: string;
}

export interface KbChunk {
  id: number;
  seq: number;
  content: string;
  char_count: number;
  metadata: {
    source_type?: string;
    sheet?: string;
    row_range?: [number, number];
    product_name?: string;
    page?: number;
    heading?: string;
  } | null;
}

export interface AdminStats {
  document_count: number;
  ready_document_count: number;
  chunk_count: number;
  total_chars: number;
  total_users: number;
  total_sessions: number;
  total_questions: number;
  qa_last_7_days: number;
  retrieval_count: number;
  cache_hit_rate: number | null;
  avg_latency_ms: number | null;
  kb_version: number;
}

export interface AdminSettings {
  embedding_model: string;
  embedding_provider: string;
  rerank_enabled: boolean;
  min_score_threshold: number;
  kb_version: number;
  chunk_size: number;
  vector_top_k: number;
  final_top_k: number;
  llm_model: string;
}
