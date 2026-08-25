/** 会话与问答 API */
import { api } from "./axios";
import type { ChatMessage, ChatSession } from "../types";

export const chatApi = {
  listSessions: (page = 1, pageSize = 50) =>
    api.get<ChatSession[]>("/sessions", { params: { page, page_size: pageSize } }).then((r) => r.data),

  createSession: (title?: string) =>
    api.post<ChatSession>("/sessions", { title }).then((r) => r.data),

  renameSession: (id: number, title: string) =>
    api.patch<ChatSession>(`/sessions/${id}`, { title }).then((r) => r.data),

  deleteSession: (id: number) => api.delete(`/sessions/${id}`).then((r) => r.data),

  listMessages: (sessionId: number, beforeSeq?: number, limit = 50) =>
    api
      .get<ChatMessage[]>(`/sessions/${sessionId}/messages`, { params: { before_seq: beforeSeq, limit } })
      .then((r) => r.data),

  feedback: (messageId: number, feedback: number) =>
    api.post(`/chat/messages/${messageId}/feedback`, { feedback }).then((r) => r.data),
};
