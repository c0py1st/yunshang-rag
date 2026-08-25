/** 知识库管理 API（仅管理员） */
import { api } from "./axios";
import type { AdminSettings, AdminStats, KbChunk, KbDocument } from "../types";

export const kbApi = {
  upload: (files: File[]) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    return api.post<KbDocument>("/admin/documents/upload", form).then((r) => r.data);
  },

  listDocuments: (params?: { status?: string; page?: number; page_size?: number }) =>
    api.get<KbDocument[]>("/admin/documents", { params }).then((r) => r.data),

  getDocument: (id: number) => api.get<KbDocument>(`/admin/documents/${id}`).then((r) => r.data),

  listChunks: (docId: number, params?: { page?: number; page_size?: number; keyword?: string }) =>
    api.get<{ total: number; items: KbChunk[] }>(`/admin/documents/${docId}/chunks`, { params }).then((r) => r.data),

  retry: (id: number) => api.post<KbDocument>(`/admin/documents/${id}/retry`).then((r) => r.data),

  delete: (id: number) => api.delete(`/admin/documents/${id}`).then((r) => r.data),

  stats: () => api.get<AdminStats>("/admin/stats").then((r) => r.data),

  getSettings: () => api.get<AdminSettings>("/admin/settings").then((r) => r.data),

  updateSettings: (body: Partial<Pick<AdminSettings, "rerank_enabled" | "min_score_threshold">>) =>
    api.put<AdminSettings>("/admin/settings", body).then((r) => r.data),

  clearCache: () => api.post("/admin/cache/clear").then((r) => r.data),
};
