/** 主聊天页：会话侧边栏 + 流式问答 + 引用卡片 + 历史分页 */
import { useCallback, useEffect, useRef, useState } from "react";
import { App, Button, Dropdown, Input, Modal, Space, Typography, Form } from "antd";
import {
  SendOutlined,
  UserOutlined,
  DatabaseOutlined,
  KeyOutlined,
  LogoutOutlined,
} from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import { MessageList } from "../../components/Chat/MessageList";
import { SessionSidebar } from "../../components/Chat/SessionSidebar";
import { chatApi } from "../../api/chat";
import { authApi } from "../../api/auth";
import { chatStream } from "../../api/sse";
import { useAuthStore } from "../../stores/authStore";
import { errMsg } from "../../api/axios";
import type { ChatMessage, ChatSession, Citation, StreamMessage } from "../../types";

let tempId = -1;
const nextTempId = () => tempId--;

export default function ChatPage() {
  const { message } = App.useApp();
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);
  const logout = useAuthStore((s) => s.logout);

  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [messages, setMessages] = useState<StreamMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [hasMore, setHasMore] = useState(true);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const [pwdOpen, setPwdOpen] = useState(false);
  const [pwdLoading, setPwdLoading] = useState(false);

  const abortRef = useRef<AbortController | null>(null);
  const activeIdRef = useRef<number | null>(null);
  activeIdRef.current = activeId;

  const loadSessions = useCallback(async () => {
    try {
      const list = await chatApi.listSessions();
      setSessions(list);
    } catch (e) {
      message.error(errMsg(e));
    }
  }, [message]);

  useEffect(() => {
    loadSessions();
  }, [loadSessions]);

  const loadMessages = useCallback(
    async (sessionId: number, beforeSeq?: number) => {
      try {
        const list = await chatApi.listMessages(sessionId, beforeSeq);
        if (beforeSeq) {
          setMessages((prev) => [...list, ...prev]);
        } else {
          setMessages(list);
          setHasMore(list.length >= 50);
        }
      } catch (e) {
        message.error(errMsg(e));
      }
    },
    [message]
  );

  const selectSession = useCallback(
    async (id: number) => {
      if (id === activeIdRef.current) return;
      abortRef.current?.abort();
      setActiveId(id);
      setMessages([]);
      setHasMore(true);
      await loadMessages(id);
    },
    [loadMessages]
  );

  const loadMore = useCallback(async () => {
    if (!activeIdRef.current || !hasMore || loadingHistory) return;
    setLoadingHistory(true);
    try {
      const earliest = messages[0]?.seq;
      if (earliest === undefined) return;
      const list = await chatApi.listMessages(activeIdRef.current, earliest);
      setMessages((prev) => [...list, ...prev]);
      setHasMore(list.length >= 50);
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setLoadingHistory(false);
    }
  }, [hasMore, loadingHistory, messages, message]);

  const send = useCallback(async () => {
    const text = input.trim();
    if (!text || sending) return;
    setInput("");
    setSending(true);

    // 占位用户消息 + 占位助手消息（citations 事件到达后填充）
    const userMsg: StreamMessage = {
      id: nextTempId(),
      session_id: activeIdRef.current ?? 0,
      role: "user",
      content: text,
      seq: messages.length + 1,
      citations: null,
      feedback: null,
      created_at: new Date().toISOString(),
    };
    const botMsg: StreamMessage = {
      id: nextTempId(),
      session_id: activeIdRef.current ?? 0,
      role: "assistant",
      content: "",
      seq: messages.length + 2,
      citations: null,
      feedback: null,
      created_at: new Date().toISOString(),
      streaming: true,
    };
    setMessages((prev) => [...prev, userMsg, botMsg]);
    let botId = botMsg.id;

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await chatStream(
        { session_id: activeIdRef.current, message: text },
        (ev) => {
          switch (ev.type) {
            case "meta": {
              const sid = ev.data.session_id as number;
              if (!activeIdRef.current) {
                setActiveId(sid);
                loadSessions();
              }
              break;
            }
            case "citations": {
              const cites = (ev.data.citations ?? []) as Citation[];
              setMessages((prev) =>
                prev.map((m) => (m.id === botId ? { ...m, citations: cites } : m))
              );
              break;
            }
            case "delta": {
              const piece = ev.data.content as string;
              setMessages((prev) =>
                prev.map((m) => (m.id === botId ? { ...m, content: m.content + piece } : m))
              );
              break;
            }
            case "done": {
              if (ev.data.message_id) botId = ev.data.message_id;
              const appended = ev.data.appended_sources as boolean | undefined;
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === botId
                    ? { ...m, id: ev.data.message_id ?? m.id, streaming: false, appended_sources: appended }
                    : m
                )
              );
              setSending(false);
              loadSessions();
              break;
            }
            case "error": {
              setMessages((prev) =>
                prev.map((m) => (m.id === botId ? { ...m, streaming: false } : m))
              );
              setMessages((prev) => prev.filter((m) => !(m.id === botId && !m.content)));
              setSending(false);
              message.error(ev.data.message ?? "回答失败，请重试");
              break;
            }
          }
        },
        controller.signal
      );
    } catch (e: any) {
      if (e?.name === "AbortError") return;
      setMessages((prev) => prev.map((m) => (m.id === botId ? { ...m, streaming: false } : m)));
      setSending(false);
      message.error(e?.message ?? "请求失败");
    } finally {
      setSending(false);
    }
  }, [input, sending, messages, message, loadSessions]);

  const feedback = useCallback(
    async (messageId: number, fb: number) => {
      try {
        await chatApi.feedback(messageId, fb);
        setMessages((prev) =>
          prev.map((m) => (m.id === messageId ? { ...m, feedback: fb === 0 ? null : fb } : m))
        );
      } catch (e) {
        message.error(errMsg(e));
      }
    },
    [message]
  );

  const doLogout = async () => {
    try {
      await authApi.logout();
    } catch { /* ignore */ }
    logout();
    navigate("/login");
  };

  return (
    <div style={{ display: "flex", height: "100vh", background: "#f5f5f5" }}>
      {/* 侧边栏 */}
      <div
        style={{
          width: 250,
          background: "#fff",
          borderRight: "1px solid #f0f0f0",
          padding: 16,
          display: "flex",
          flexDirection: "column",
        }}
      >
        <div style={{ marginBottom: 16 }}>
          <Typography.Title level={5} style={{ margin: 0 }}>
            🛒 云商知识库问答
          </Typography.Title>
        </div>
        <div style={{ flex: 1, minHeight: 0 }}>
          <SessionSidebar
            sessions={sessions}
            activeId={activeId}
            onSelect={selectSession}
            onCreated={(s) => setSessions((prev) => [s, ...prev])}
            onChanged={loadSessions}
          />
        </div>
      </div>

      {/* 主区 */}
      <div style={{ flex: 1, display: "flex", flexDirection: "column", minWidth: 0 }}>
        <div
          style={{
            height: 56,
            background: "#fff",
            borderBottom: "1px solid #f0f0f0",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            padding: "0 20px",
          }}
        >
          <Typography.Text strong>
            {sessions.find((s) => s.id === activeId)?.title ?? "新会话"}
          </Typography.Text>
          <Space>
            {user?.is_admin && (
              <Button icon={<DatabaseOutlined />} onClick={() => navigate("/admin")}>
                知识库管理
              </Button>
            )}
            <Dropdown
              menu={{
                items: [
                  { key: "pwd", icon: <KeyOutlined />, label: "修改密码" },
                  { type: "divider" },
                  { key: "logout", icon: <LogoutOutlined />, label: "退出登录", danger: true },
                ],
                onClick: ({ key }) => {
                  if (key === "pwd") setPwdOpen(true);
                  if (key === "logout") doLogout();
                },
              }}
            >
              <Button icon={<UserOutlined />}>{user?.username}</Button>
            </Dropdown>
          </Space>
        </div>

        <MessageList
          messages={messages}
          loadingHistory={loadingHistory}
          hasMore={hasMore}
          onLoadMore={loadMore}
          onFeedback={feedback}
        />

        <div style={{ padding: "12px 20px 20px", background: "#fff", borderTop: "1px solid #f0f0f0" }}>
          <div style={{ maxWidth: 860, margin: "0 auto" }}>
            <Input.TextArea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="请输入关于商品的问题，例如：小米手环9支持NFC吗？Enter 发送，Shift+Enter 换行"
              autoSize={{ minRows: 2, maxRows: 6 }}
              onPressEnter={(e) => {
                if (!e.shiftKey) {
                  e.preventDefault();
                  send();
                }
              }}
              disabled={sending}
              style={{ borderRadius: 10 }}
            />
            <div style={{ display: "flex", justifyContent: "space-between", marginTop: 8 }}>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                回答将引用知识库片段，请以知识库信息为准
              </Typography.Text>
              <Button
                type="primary"
                icon={<SendOutlined />}
                loading={sending}
                onClick={send}
                disabled={!input.trim()}
              >
                发送
              </Button>
            </div>
          </div>
        </div>
      </div>

      <ChangePasswordModal
        open={pwdOpen}
        onCancel={() => setPwdOpen(false)}
        loading={pwdLoading}
        onOk={async (oldPwd, newPwd) => {
          setPwdLoading(true);
          try {
            await authApi.changePassword(oldPwd, newPwd);
            message.success("密码已修改，请重新登录");
            setPwdOpen(false);
            doLogout();
          } catch (e) {
            message.error(errMsg(e));
          } finally {
            setPwdLoading(false);
          }
        }}
      />
    </div>
  );
}

function ChangePasswordModal({
  open,
  onCancel,
  onOk,
  loading,
}: {
  open: boolean;
  onCancel: () => void;
  onOk: (oldPwd: string, newPwd: string) => void;
  loading: boolean;
}) {
  const [form] = Form.useForm();
  return (
    <Modal
      open={open}
      title="修改密码"
      onCancel={onCancel}
      onOk={() => form.submit()}
      confirmLoading={loading}
      okText="确认修改"
      width={400}
      destroyOnClose
    >
      <Form
        form={form}
        layout="vertical"
        onFinish={({ old_password, new_password }) => onOk(old_password, new_password)}
      >
        <Form.Item name="old_password" label="原密码" rules={[{ required: true, message: "请输入原密码" }]}>
          <Input.Password placeholder="原密码" />
        </Form.Item>
        <Form.Item
          name="new_password"
          label="新密码"
          rules={[
            { required: true, message: "请输入新密码" },
            { min: 8, message: "密码至少 8 位" },
            {
              validator: (_, v) =>
                v && /[a-zA-Z]/.test(v) && /\d/.test(v)
                  ? Promise.resolve()
                  : Promise.reject(new Error("密码需同时包含字母和数字")),
            },
          ]}
        >
          <Input.Password placeholder="新密码（≥8位，含字母和数字）" />
        </Form.Item>
        <Form.Item
          name="confirm"
          label="确认新密码"
          dependencies={["new_password"]}
          rules={[
            { required: true, message: "请确认新密码" },
            ({ getFieldValue }) => ({
              validator: (_, v) =>
                !v || getFieldValue("new_password") === v
                  ? Promise.resolve()
                  : Promise.reject(new Error("两次输入不一致")),
            }),
          ]}
        >
          <Input.Password placeholder="确认新密码" />
        </Form.Item>
      </Form>
    </Modal>
  );
}
