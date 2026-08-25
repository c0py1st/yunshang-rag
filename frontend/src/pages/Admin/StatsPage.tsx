/** 知识库统计与运行时设置 */
import { useCallback, useEffect, useState } from "react";
import {
  App,
  Button,
  Card,
  Col,
  Popconfirm,
  Row,
  Space,
  Statistic,
  Switch,
  Tag,
  Typography,
} from "antd";
import {
  FileTextOutlined,
  FileSearchOutlined,
  DatabaseOutlined,
  TeamOutlined,
  MessageOutlined,
  ThunderboltOutlined,
  ClearOutlined,
} from "@ant-design/icons";
import { kbApi } from "../../api/kb";
import { errMsg } from "../../api/axios";
import type { AdminSettings, AdminStats } from "../../types";

export default function StatsPage() {
  const { message } = App.useApp();
  const [stats, setStats] = useState<AdminStats | null>(null);
  const [settings, setSettings] = useState<AdminSettings | null>(null);
  const [rerankLoading, setRerankLoading] = useState(false);

  const load = useCallback(async () => {
    try {
      const [s, cfg] = await Promise.all([kbApi.stats(), kbApi.getSettings()]);
      setStats(s);
      setSettings(cfg);
    } catch (e) {
      message.error(errMsg(e));
    }
  }, [message]);

  useEffect(() => {
    load();
    const timer = setInterval(load, 10000);
    return () => clearInterval(timer);
  }, [load]);

  const toggleRerank = async (enabled: boolean) => {
    setRerankLoading(true);
    try {
      const cfg = await kbApi.updateSettings({ rerank_enabled: enabled });
      setSettings(cfg);
      message.success(`重排已${enabled ? "开启" : "关闭"}`);
    } catch (e) {
      message.error(errMsg(e));
    } finally {
      setRerankLoading(false);
    }
  };

  const items = [
    { title: "文档总数", value: stats?.document_count ?? 0, icon: <FileTextOutlined />, color: "#1677ff" },
    { title: "已就绪文档", value: stats?.ready_document_count ?? 0, icon: <FileSearchOutlined />, color: "#52c41a" },
    { title: "知识分块", value: stats?.chunk_count ?? 0, icon: <DatabaseOutlined />, color: "#722ed1" },
    { title: "总字数", value: stats?.total_chars ?? 0, icon: <ThunderboltOutlined />, color: "#fa8c16" },
    { title: "用户数", value: stats?.total_users ?? 0, icon: <TeamOutlined />, color: "#13c2c2" },
    { title: "会话数", value: stats?.total_sessions ?? 0, icon: <MessageOutlined />, color: "#eb2f96" },
  ];

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      <Card title="知识库概况">
        <Row gutter={[16, 16]}>
          {items.map((it) => (
            <Col span={4} key={it.title}>
              <Card size="small" style={{ textAlign: "center" }}>
                <div style={{ fontSize: 22, color: it.color }}>{it.icon}</div>
                <Statistic title={it.title} value={it.value} valueStyle={{ fontSize: 20 }} />
              </Card>
            </Col>
          ))}
        </Row>
        <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
          <Col span={6}>
            <Card size="small" title="近7日问答数">
              <Statistic value={stats?.qa_last_7_days ?? 0} suffix="次" />
            </Card>
          </Col>
          <Col span={6}>
            <Card size="small" title="检索次数">
              <Statistic value={stats?.retrieval_count ?? 0} suffix="次" />
            </Card>
          </Col>
          <Col span={6}>
            <Card size="small" title="缓存命中率">
              <Statistic
                value={stats?.cache_hit_rate ? (stats.cache_hit_rate * 100).toFixed(1) : 0}
                suffix="%"
              />
            </Card>
          </Col>
          <Col span={6}>
            <Card size="small" title="平均检索耗时">
              <Statistic
                value={stats?.avg_latency_ms ? stats.avg_latency_ms.toFixed(0) : 0}
                suffix="ms"
              />
            </Card>
          </Col>
        </Row>
      </Card>

      <Card title="运行时设置">
        <Space direction="vertical" size={14} style={{ width: "100%" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <div>
              <Typography.Text strong>重排（Rerank）</Typography.Text>
              <div>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  混合检索后调用 {settings?.embedding_provider === "dashscope" ? "百炼" : ""} qwen3-rerank
                  精排，提升准确率；失败自动回退
                </Typography.Text>
              </div>
            </div>
            <Switch
              checked={settings?.rerank_enabled}
              loading={rerankLoading}
              onChange={toggleRerank}
            />
          </div>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <Typography.Text strong>检索缓存</Typography.Text>
            <Popconfirm
              title="清空检索缓存？"
              description="文档变更时缓存自动失效，通常无需手动清空"
              onConfirm={async () => {
                try {
                  await kbApi.clearCache();
                  message.success("缓存已清空");
                } catch (e) {
                  message.error(errMsg(e));
                }
              }}
            >
              <Button size="small" icon={<ClearOutlined />}>
                清空缓存
              </Button>
            </Popconfirm>
          </div>
          <div>
            <Typography.Text strong>当前模型配置</Typography.Text>
            <div style={{ marginTop: 8 }}>
              <Space wrap>
                <Tag color="blue">问答：{settings?.llm_model}</Tag>
                <Tag color="purple">嵌入：{settings?.embedding_model}</Tag>
                <Tag>分块大小：{settings?.chunk_size}</Tag>
                <Tag>召回：top{settings?.vector_top_k} → top{settings?.final_top_k}</Tag>
                <Tag>知识库版本：v{stats?.kb_version}</Tag>
              </Space>
            </div>
          </div>
        </Space>
      </Card>
    </Space>
  );
}
