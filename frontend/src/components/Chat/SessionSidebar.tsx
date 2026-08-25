/** 会话侧边栏：列表 / 新建 / 重命名 / 删除 */
import { useState } from "react";
import {
  Button,
  Input,
  List,
  Modal,
  Popconfirm,
  Space,
  Tooltip,
  Typography,
  App,
} from "antd";
import {
  PlusOutlined,
  DeleteOutlined,
  EditOutlined,
  MessageOutlined,
} from "@ant-design/icons";
import dayjs from "dayjs";
import type { ChatSession } from "../../types";
import { chatApi } from "../../api/chat";
import { errMsg } from "../../api/axios";

interface Props {
  sessions: ChatSession[];
  activeId: number | null;
  onSelect: (id: number) => void;
  onCreated: (s: ChatSession) => void;
  onChanged: () => void;
}

export function SessionSidebar({ sessions, activeId, onSelect, onCreated, onChanged }: Props) {
  const [renaming, setRenaming] = useState<ChatSession | null>(null);
  const [newTitle, setNewTitle] = useState("");
  const [creating, setCreating] = useState(false);
  const { message } = App.useApp();

  const createSession = async () => {
    setCreating(true);
    try {
      const s = await chatApi.createSession();
      onCreated(s);
      onSelect(s.id);
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setCreating(false);
    }
  };

  const doRename = async () => {
    if (!renaming) return;
    const title = newTitle.trim();
    if (!title) return;
    try {
      await chatApi.renameSession(renaming.id, title);
      setRenaming(null);
      onChanged();
      message.success("已重命名");
    } catch (e) {
      message.error(errMsg(e));
    }
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%" }}>
      <Button
        type="primary"
        block
        icon={<PlusOutlined />}
        loading={creating}
        onClick={createSession}
        style={{ marginBottom: 12 }}
      >
        新建会话
      </Button>

      <div style={{ flex: 1, overflowY: "auto" }} className="kb-scrollbar">
        <List
          dataSource={sessions}
          locale={{ emptyText: "暂无会话" }}
          renderItem={(s) => (
            <div
              key={s.id}
              onClick={() => onSelect(s.id)}
              style={{
                padding: "9px 10px",
                borderRadius: 8,
                cursor: "pointer",
                marginBottom: 4,
                background: s.id === activeId ? "#e6f4ff" : "transparent",
                border: s.id === activeId ? "1px solid #91caff" : "1px solid transparent",
              }}
            >
              <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                <Space size={6} style={{ minWidth: 0 }}>
                  <MessageOutlined style={{ color: "#1677ff", fontSize: 13 }} />
                  <Typography.Text
                    ellipsis
                    style={{ fontSize: 13, maxWidth: 150 }}
                    title={s.title}
                  >
                    {s.title}
                  </Typography.Text>
                </Space>
                <Space size={0} onClick={(e) => e.stopPropagation()}>
                  <Tooltip title="重命名">
                    <Button
                      type="text"
                      size="small"
                      icon={<EditOutlined />}
                      onClick={() => {
                        setRenaming(s);
                        setNewTitle(s.title);
                      }}
                    />
                  </Tooltip>
                  <Popconfirm
                    title="删除该会话？"
                    description="会话及全部消息将被删除"
                    onConfirm={async () => {
                      try {
                        await chatApi.deleteSession(s.id);
                        onChanged();
                        message.success("已删除");
                      } catch (e) {
                        message.error(errMsg(e));
                      }
                    }}
                  >
                    <Button type="text" size="small" danger icon={<DeleteOutlined />} />
                  </Popconfirm>
                </Space>
              </div>
              <Typography.Text type="secondary" style={{ fontSize: 11, marginLeft: 22 }}>
                {dayjs(s.last_message_at).format("MM-DD HH:mm")} · {s.message_count} 条
              </Typography.Text>
            </div>
          )}
        />
      </div>

      <Modal
        open={!!renaming}
        title="重命名会话"
        onOk={doRename}
        onCancel={() => setRenaming(null)}
        okText="保存"
        width={360}
      >
        <Input
          value={newTitle}
          onChange={(e) => setNewTitle(e.target.value)}
          placeholder="输入新标题"
          maxLength={200}
          onPressEnter={doRename}
        />
      </Modal>
    </div>
  );
}
