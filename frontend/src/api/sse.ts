/** SSE 流式解析：fetch ReadableStream（EventSource 仅支持 GET，无法携带 body 与 token 头） */
import { useAuthStore } from "../stores/authStore";

export interface SseEvent {
  type: string;
  data: any;
}

export type SseHandler = (ev: SseEvent) => void;

export async function chatStream(
  body: { session_id: number | null; message: string; use_cache?: boolean },
  onEvent: SseHandler,
  signal?: AbortSignal
): Promise<void> {
  const resp = await fetch("/api/chat/stream", {
    method: "POST",
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      Authorization: `Bearer ${useAuthStore.getState().accessToken ?? ""}`,
    },
    body: JSON.stringify(body),
    signal,
  });

  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`;
    try {
      const data = await resp.json();
      msg = data?.detail?.message ?? data?.detail ?? msg;
    } catch { /* ignore */ }
    throw new Error(typeof msg === "string" ? msg : "请求失败");
  }

  if (!resp.body) throw new Error("浏览器不支持流式读取");

  const reader = resp.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    // SSE 事件以空行分隔
    const frames = buffer.split("\n\n");
    buffer = frames.pop() ?? "";

    for (const frame of frames) {
      const ev = parseFrame(frame);
      if (ev) onEvent(ev);
    }
  }

  // 收尾帧
  if (buffer.trim()) {
    const ev = parseFrame(buffer);
    if (ev) onEvent(ev);
  }
}

function parseFrame(frame: string): SseEvent | null {
  let type = "message";
  let dataStr = "";
  for (const line of frame.split("\n")) {
    if (line.startsWith(":")) continue; // 心跳注释
    if (line.startsWith("event:")) type = line.slice(6).trim();
    else if (line.startsWith("data:")) dataStr += line.slice(5).trim();
  }
  if (!dataStr) return null;
  try {
    return { type, data: JSON.parse(dataStr) };
  } catch {
    return { type, data: dataStr };
  }
}
