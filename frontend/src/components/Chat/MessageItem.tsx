/** 单条消息：用户气泡 / 助手回答（markdown + 引用角标 + 反馈按钮 + 参考来源折叠） */
import { memo } from "react";
import { Avatar, Button, Collapse, Space, Typography, Tooltip } from "antd";
import {
  RobotOutlined,
  UserOutlined,
  LikeOutlined,
  LikeFilled,
  DislikeOutlined,
  DislikeFilled,
} from "@ant-design/icons";
import { CitationMarkdown } from "./CitationMarkdown";
import type { Citation, StreamMessage } from "../../types";

interface Props {
  msg: StreamMessage;
  onFeedback?: (messageId: number, feedback: number) => void;
}

function MessageItemInner({ msg, onFeedback }: Props) {
  const isUser = msg.role === "user";

  const feedbackBtn = (value: 1 | -1) => {
    const active = msg.feedback === value;
    const icon =
      value === 1 ? (
        active ? <LikeFilled style={{ color: "#1677ff" }} /> : <LikeOutlined />
      ) : active ? (
        <DislikeFilled style={{ color: "#ff4d4f" }} />
      ) : (
        <DislikeOutlined />
      );
    return (
      <Tooltip title={active ? "取消评价" : value === 1 ? "回答有帮助" : "回答不准确"}>
        <Button
          type="text"
          size="small"
          icon={icon}
          onClick={() => onFeedback?.(msg.id, active ? 0 : value)}
        />
      </Tooltip>
    );
  };

  return (
    <div
      style={{
        display: "flex",
        gap: 10,
        marginBottom: 20,
        flexDirection: isUser ? "row-reverse" : "row",
      }}
    >
      <Avatar
        style={{
          background: isUser ? "#1677ff" : "#722ed1",
          flexShrink: 0,
          marginTop: 4,
        }}
        icon={isUser ? <UserOutlined /> : <RobotOutlined />}
      />
      <div style={{ maxWidth: "78%", minWidth: 0 }}>
        <div
          style={{
            background: isUser ? "#1677ff" : "#fff",
            color: isUser ? "#fff" : "rgba(0,0,0,.88)",
            padding: "10px 14px",
            borderRadius: 12,
            boxShadow: "0 1px 2px rgba(0,0,0,.06)",
            border: isUser ? "none" : "1px solid #f0f0f0",
          }}
        >
          {isUser ? (
            <div style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{msg.content}</div>
          ) : (
            <>
              <CitationMarkdown content={msg.content} citations={msg.citations ?? []} />
              {msg.streaming && <span className="kb-typing">▍</span>}
            </>
          )}
        </div>

        {/* 参考来源折叠区（模型未使用角标但确实检索到内容时） */}
        {!isUser && msg.appended_sources && msg.citations && msg.citations.length > 0 && (
          <div style={{ marginTop: 8 }}>
            <Collapse
              size="small"
              ghost
              items={[
                {
                  key: "sources",
                  label: (
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      📚 参考来源（{msg.citations.length} 条知识库片段）
                    </Typography.Text>
                  ),
                  children: (
                    <Space direction="vertical" size={6} style={{ width: "100%" }}>
                      {msg.citations.map((c: Citation) => (
                        <div
                          key={c.chunk_id}
                          style={{
                            fontSize: 12,
                            color: "#595959",
                            background: "#fafafa",
                            padding: "6px 10px",
                            borderRadius: 6,
                          }}
                        >
                          <Typography.Text strong style={{ fontSize: 12 }}>
                            📄 {c.filename}
                            {c.product_name ? ` · ${c.product_name}` : ""}
                          </Typography.Text>
                          <div style={{ whiteSpace: "pre-wrap", marginTop: 4, maxHeight: 80, overflow: "auto" }}>
                            {c.excerpt}
                          </div>
                        </div>
                      ))}
                    </Space>
                  ),
                },
              ]}
            />
          </div>
        )}

        {!isUser && (
          <Space size={0} style={{ marginTop: 4, marginLeft: 4 }}>
            {feedbackBtn(1)}
            {feedbackBtn(-1)}
            {msg.model && (
              <Typography.Text type="secondary" style={{ fontSize: 11, marginLeft: 6 }}>
                模型：{msg.model}
              </Typography.Text>
            )}
          </Space>
        )}
      </div>
    </div>
  );
}

export const MessageItem = memo(MessageItemInner);
