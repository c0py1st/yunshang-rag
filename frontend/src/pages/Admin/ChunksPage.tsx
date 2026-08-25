/** 分块查看：分页 + 关键词检索（质检分块质量） */
import { useCallback, useEffect, useState } from "react";
import { App, Button, Card, Input, Pagination, Space, Tag, Typography } from "antd";
import { ArrowLeftOutlined, SearchOutlined } from "@ant-design/icons";
import { useNavigate, useParams } from "react-router-dom";
import { kbApi } from "../../api/kb";
import { errMsg } from "../../api/axios";
import type { KbChunk, KbDocument } from "../../types";

export default function ChunksPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { message } = App.useApp();
  const [doc, setDoc] = useState<KbDocument | null>(null);
  const [chunks, setChunks] = useState<KbChunk[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [keyword, setKeyword] = useState("");
  const [loading, setLoading] = useState(false);

  const load = useCallback(
    async (p: number, kw: string) => {
      if (!id) return;
      setLoading(true);
      try {
        const data = await kbApi.listChunks(parseInt(id), {
          page: p,
          page_size: 20,
          keyword: kw || undefined,
        });
        setChunks(data.items);
        setTotal(data.total);
      } catch (e) {
        message.error(errMsg(e));
      } finally {
        setLoading(false);
      }
    },
    [id, message]
  );

  useEffect(() => {
    if (!id) return;
    kbApi.getDocument(parseInt(id)).then(setDoc).catch((e) => message.error(errMsg(e)));
  }, [id, message]);

  useEffect(() => {
    load(page, keyword);
  }, [page, keyword, load]);

  return (
    <Card
      title={
        <Space>
          <Button icon={<ArrowLeftOutlined />} onClick={() => navigate("/admin")} type="text" />
          <span>分块详情：{doc?.filename ?? "..."}</span>
          {doc && <Tag color="blue">{doc.chunk_count} 块</Tag>}
          {doc && <Tag>{doc.total_chars.toLocaleString()} 字</Tag>}
        </Space>
      }
      extra={
        <Input.Search
          placeholder="按内容关键词检索分块（如：手环）"
          allowClear
          style={{ width: 300 }}
          onSearch={(v) => {
            setPage(1);
            setKeyword(v.trim());
          }}
        />
      }
    >
      <Space direction="vertical" size={12} style={{ width: "100%" }}>
        {chunks.map((c, i) => (
          <div
            key={c.id}
            style={{
              background: "#fafafa",
              border: "1px solid #f0f0f0",
              borderRadius: 8,
              padding: "10px 14px",
            }}
          >
            <Space size={8} style={{ marginBottom: 6 }}>
              <Tag color="blue">#{c.seq}</Tag>
              {c.metadata?.source_type && <Tag>{c.metadata.source_type}</Tag>}
              {c.metadata?.product_name && <Tag color="green">商品：{c.metadata.product_name}</Tag>}
              {c.metadata?.sheet && <Tag>工作表：{c.metadata.sheet}</Tag>}
              {c.metadata?.page && <Tag>第 {c.metadata.page} 页</Tag>}
              {c.metadata?.row_range && (
                <Tag>行 {c.metadata.row_range[0]}-{c.metadata.row_range[1]}</Tag>
              )}
            </Space>
            <Typography.Paragraph style={{ marginBottom: 0, whiteSpace: "pre-wrap" }} ellipsis={{ rows: 4, expandable: true, symbol: "展开" }}>
              {c.content}
            </Typography.Paragraph>
          </div>
        ))}

        {total > 0 && (
          <div style={{ textAlign: "right" }}>
            <Pagination
              current={page}
              pageSize={20}
              total={total}
              showTotal={(t) => `共 ${t} 个分块`}
              onChange={(p) => {
                setPage(p);
                load(p, keyword);
              }}
            />
          </div>
        )}
        {total === 0 && !loading && (
          <Typography.Text type="secondary">未找到匹配的分块</Typography.Text>
        )}
      </Space>
    </Card>
  );
}
