/** 回答渲染：react-markdown + 引用角标（[n] / 【n】 -> 可点击 sup） */
import { memo, useMemo } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Popover, Typography } from "antd";
import type { Citation } from "../../types";

const CITE_RE = /[\[\【](\d+)[\]\】]/g;

/** 将文本拆分为 [普通段, 引用标记, 普通段, ...] */
function splitWithCitations(text: string): Array<{ type: "text" | "cite"; value: string }> {
  const parts: Array<{ type: "text" | "cite"; value: string }> = [];
  let last = 0;
  for (const m of text.matchAll(CITE_RE)) {
    if (m.index! > last) parts.push({ type: "text", value: text.slice(last, m.index) });
    parts.push({ type: "cite", value: m[1] });
    last = m.index! + m[0].length;
  }
  if (last < text.length) parts.push({ type: "text", value: text.slice(last) });
  return parts;
}

function CitationMarkdownInner({
  content,
  citations,
}: {
  content: string;
  citations: Citation[];
}) {
  const parts = useMemo(() => splitWithCitations(content), [content]);
  const citeMap = useMemo(() => {
    const m = new Map<number, Citation>();
    citations.forEach((c) => m.set(c.idx, c));
    return m;
  }, [citations]);

  return (
    <div className="kb-answer">
      {parts.map((p, i) =>
        p.type === "cite" ? (
          <CitationBadge key={i} idx={parseInt(p.value)} citation={citeMap.get(parseInt(p.value))} />
        ) : (
          <ReactMarkdown key={i} remarkPlugins={[remarkGfm]}>
            {p.value}
          </ReactMarkdown>
        )
      )}
    </div>
  );
}

function CitationBadge({ idx, citation }: { idx: number; citation?: Citation }) {
  if (!citation) {
    return (
      <sup className="kb-cite" style={{ marginLeft: 1 }}>
        [{idx}]
      </sup>
    );
  }
  return (
    <Popover
      content={
        <div style={{ maxWidth: 360 }}>
          <Typography.Text strong style={{ fontSize: 12 }}>
            📄 {citation.filename}
            {citation.product_name ? ` · ${citation.product_name}` : ""}
            {citation.page ? ` · 第${citation.page}页` : ""}
            {citation.sheet ? ` · 工作表「${citation.sheet}」` : ""}
          </Typography.Text>
          <div
            style={{
              marginTop: 6,
              fontSize: 12,
              color: "#595959",
              maxHeight: 160,
              overflow: "auto",
              whiteSpace: "pre-wrap",
              background: "#fafafa",
              padding: 8,
              borderRadius: 6,
            }}
          >
            {citation.excerpt}
          </div>
        </div>
      }
      placement="top"
      trigger="click"
    >
      <sup
        className="kb-cite kb-cite-clickable"
        style={{ marginLeft: 1, cursor: "pointer", color: "#1677ff", fontWeight: 600 }}
      >
        [{idx}]
      </sup>
    </Popover>
  );
}

export const CitationMarkdown = memo(CitationMarkdownInner);
