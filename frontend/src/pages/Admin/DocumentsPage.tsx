/** 知识库文档管理：上传 / 状态 / 分块查看 / 重试 / 删除 */
import { useCallback, useEffect, useRef, useState } from "react";
import {
  App,
  Badge,
  Button,
  Card,
  Popconfirm,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
  Upload,
} from "antd";
import {
  DeleteOutlined,
  EyeOutlined,
  RedoOutlined,
  UploadOutlined,
  InboxOutlined,
} from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import dayjs from "dayjs";
import { kbApi } from "../../api/kb";
import { errMsg } from "../../api/axios";
import type { KbDocument } from "../../types";

const STATUS_META: Record<string, { color: string; text: string }> = {
  pending: { color: "default", text: "待处理" },
  processing: { color: "processing", text: "处理中" },
  ready: { color: "success", text: "已就绪" },
  failed: { color: "error", text: "失败" },
};

export default function DocumentsPage() {
  const { message } = App.useApp();
  const navigate = useNavigate();
  const [docs, setDocs] = useState<KbDocument[]>([]);
  const [loading, setLoading] = useState(false);
  const [filter, setFilter] = useState<string | undefined>();
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const load = useCallback(
    async (showSpin = true) => {
      if (showSpin) setLoading(true);
      try {
        const list = await kbApi.listDocuments({ status: filter });
        setDocs(list);
      } catch (e) {
        message.error(errMsg(e));
      } finally {
        if (showSpin) setLoading(false);
      }
    },
    [filter, message]
  );

  useEffect(() => {
    load();
  }, [load]);

  // 有处理中的文档时轮询（2.5s）
  useEffect(() => {
    const hasProcessing = docs.some((d) => d.status === "pending" || d.status === "processing");
    if (hasProcessing && !timerRef.current) {
      timerRef.current = setInterval(() => load(false), 2500);
    } else if (!hasProcessing && timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
      timerRef.current = null;
    };
  }, [docs, load]);

  const onUpload = async (files: File[]) => {
    try {
      const doc = await kbApi.upload(files);
      message.success(`「${doc.filename}」上传成功，开始解析`);
      load(false);
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      if (Array.isArray(detail?.errors)) {
        message.error(
          detail.errors.map((x: any) => `${x.filename}: ${x.error}`).join("；")
        );
      } else {
        message.error(errMsg(e));
      }
      load(false);
    }
  };

  return (
    <Space direction="vertical" size={16} style={{ width: "100%" }}>
      <Card>
        <Upload.Dragger
          multiple
          accept=".pdf,.docx,.xlsx,.xls,.csv,.md,.txt"
          showUploadList={false}
          customRequest={({ file }) => onUpload([file as File])}
        >
          <p className="ant-upload-drag-icon">
            <InboxOutlined />
          </p>
          <p className="ant-upload-text">点击或拖拽文件到此处上传</p>
          <p className="ant-upload-hint">
            支持 PDF / Word / Excel / CSV / Markdown / TXT，单个 ≤50MB；Excel 商品表将按商品行智能切块
          </p>
        </Upload.Dragger>
      </Card>

      <Card
        title={
          <Space>
            文档列表
            <Badge count={docs.filter((d) => d.status === "ready").length} color="green" showZero />
          </Space>
        }
        extra={
          <Space>
            <Button.Group>
              {["", "pending", "processing", "ready", "failed"].map((s) => (
                <Button
                  key={s}
                  size="small"
                  type={filter === s ? "primary" : "default"}
                  onClick={() => setFilter(s)}
                >
                  {s ? STATUS_META[s].text : "全部"}
                </Button>
              ))}
            </Button.Group>
            <Tooltip title="上传后自动解析并向量化">
              <Upload
                multiple
                showUploadList={false}
                accept=".pdf,.docx,.xlsx,.xls,.csv,.md,.txt"
                customRequest={({ file }) => onUpload([file as File])}
              >
                <Button type="primary" icon={<UploadOutlined />}>
                  上传文档
                </Button>
              </Upload>
            </Tooltip>
          </Space>
        }
      >
        <Table<KbDocument>
          rowKey="id"
          dataSource={docs}
          loading={loading}
          size="middle"
          pagination={{ pageSize: 10, showTotal: (t) => `共 ${t} 个文档` }}
          columns={[
            {
              title: "文件名",
              dataIndex: "filename",
              ellipsis: true,
              render: (v: string, r) => (
                <Space>
                  <Typography.Text strong>{v}</Typography.Text>
                  <Tag>{r.file_type.toUpperCase()}</Tag>
                </Space>
              ),
            },
            {
              title: "状态",
              dataIndex: "status",
              width: 100,
              render: (s: string) => {
                const meta = STATUS_META[s];
                return <Badge status={meta.color as any} text={meta.text} />;
              },
            },
            {
              title: "分块数",
              dataIndex: "chunk_count",
              width: 90,
              render: (v: number) => v || "-",
            },
            {
              title: "字数",
              dataIndex: "total_chars",
              width: 90,
              render: (v: number) => v.toLocaleString() || "-",
            },
            {
              title: "大小",
              dataIndex: "file_size",
              width: 90,
              render: (v: number) => (v / 1024).toFixed(1) + " KB",
            },
            {
              title: "解析信息",
              dataIndex: "parser_info",
              width: 140,
              render: (v: KbDocument["parser_info"]) =>
                v
                  ? [
                      v.sheets ? `工作表: ${v.sheets.join(",")}` : null,
                      v.pages ? `页数: ${v.pages}` : null,
                      v.rows ? `数据行: ${v.rows}` : null,
                    ]
                      .filter(Boolean)
                      .join(" · ")
                  : "-",
            },
            {
              title: "上传时间",
              dataIndex: "created_at",
              width: 130,
              render: (v: string) => dayjs(v).format("YYYY-MM-DD HH:mm"),
            },
            {
              title: "操作",
              key: "action",
              width: 170,
              render: (_, r) => (
                <Space size={4}>
                  {r.status === "ready" && (
                    <Tooltip title="查看分块">
                      <Button
                        size="small"
                        icon={<EyeOutlined />}
                        onClick={() => navigate(`/admin/documents/${r.id}/chunks`)}
                      />
                    </Tooltip>
                  )}
                  {(r.status === "failed" || r.status === "pending") && (
                    <Tooltip title="重新处理">
                      <Button
                        size="small"
                        icon={<RedoOutlined />}
                        onClick={async () => {
                          try {
                            await kbApi.retry(r.id);
                            message.success("已重新入队");
                            load(false);
                          } catch (e) {
                            message.error(errMsg(e));
                          }
                        }}
                      />
                    </Tooltip>
                  )}
                  <Popconfirm
                    title="删除该文档？"
                    description="将同时删除其向量索引与分块"
                    onConfirm={async () => {
                      try {
                        await kbApi.delete(r.id);
                        message.success("已删除");
                        load(false);
                      } catch (e) {
                        message.error(errMsg(e));
                      }
                    }}
                  >
                    <Button size="small" danger icon={<DeleteOutlined />} />
                  </Popconfirm>
                </Space>
              ),
            },
          ]}
          expandable={{
            expandedRowRender: (r) =>
              r.error_message ? (
                <Typography.Text type="danger">失败原因：{r.error_message}</Typography.Text>
              ) : (
                <Typography.Text type="secondary">
                  SHA256：{r.file_size ? "" : ""}（用于去重校验）
                </Typography.Text>
              ),
          }}
        />
      </Card>
    </Space>
  );
}
