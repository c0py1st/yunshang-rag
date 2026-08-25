/** 消息列表：虚拟滚动（仅渲染可视区）+ 上滑加载历史（游标分页） */
import { useCallback, useEffect, useMemo, useRef } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import { Spin, Empty } from "antd";
import { MessageItem } from "./MessageItem";
import type { StreamMessage } from "../../types";

interface Props {
  messages: StreamMessage[];
  loadingHistory: boolean;
  hasMore: boolean;
  onLoadMore: () => void;
  onFeedback: (messageId: number, feedback: number) => void;
}

export function MessageList({ messages, loadingHistory, hasMore, onLoadMore, onFeedback }: Props) {
  const parentRef = useRef<HTMLDivElement>(null);
  const loadMoreRef = useRef(onLoadMore);
  loadMoreRef.current = onLoadMore;

  const virtualizer = useVirtualizer({
    count: messages.length,
    getScrollElement: () => parentRef.current,
    estimateSize: () => 96,
    overscan: 6,
    // 动态高度测量
    measureElement: (el) => el.getBoundingClientRect().height,
  });

  // 上滑到顶部附近 -> 加载更早历史
  useEffect(() => {
    const el = virtualizer.scrollElement;
    if (!el) return;
    const handler = () => {
      if (el.scrollTop < 60 && hasMore && !loadingHistory) {
        loadMoreRef.current();
      }
    };
    el.addEventListener("scroll", handler);
    return () => el.removeEventListener("scroll", handler);
  }, [virtualizer, hasMore, loadingHistory]);

  // 新消息时自动滚到底部（用户未主动上翻时）
  const scrollToBottom = useCallback(() => {
    const el = parentRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, []);

  const lastSeq = useMemo(() => messages[messages.length - 1]?.seq ?? 0, [messages]);
  const lastSeqRef = useRef(lastSeq);
  useEffect(() => {
    if (lastSeq > lastSeqRef.current) {
      // 新消息到来（流式增量也算，但流式期间不打断滚动）
      const el = parentRef.current;
      if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 400) {
        scrollToBottom();
      }
    }
    lastSeqRef.current = lastSeq;
  }, [lastSeq, scrollToBottom]);

  const items = virtualizer.getVirtualItems();

  return (
    <div
      ref={parentRef}
      style={{ flex: 1, overflowY: "auto", padding: "20px 8px" }}
      className="kb-scrollbar"
    >
      <div
        style={{
          height: virtualizer.getTotalSize(),
          width: "100%",
          maxWidth: 860,
          margin: "0 auto",
          position: "relative",
        }}
      >
        {items.map((vi) => {
          const msg = messages[vi.index];
          return (
            <div
              key={msg.id ?? `pending-${vi.index}`}
              data-index={vi.index}
              ref={virtualizer.measureElement}
              style={{
                position: "absolute",
                top: 0,
                left: 0,
                width: "100%",
                transform: `translateY(${vi.start}px)`,
              }}
            >
              <MessageItem msg={msg} onFeedback={onFeedback} />
            </div>
          );
        })}
      </div>

      {loadingHistory && (
        <div style={{ textAlign: "center", padding: 8 }}>
          <Spin size="small" /> <span style={{ marginLeft: 8, color: "#999" }}>加载更早消息…</span>
        </div>
      )}
      {!hasMore && messages.length === 0 && (
        <Empty description="开始向知识库提问吧" style={{ marginTop: 120 }} />
      )}
    </div>
  );
}
