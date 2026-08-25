/** 管理后台布局：左侧导航 + 内容区 */
import { Outlet, useNavigate } from "react-router-dom";
import { Button, Layout, Menu, Space, Typography } from "antd";
import { DatabaseOutlined, BarChartOutlined, MessageOutlined, ArrowLeftOutlined } from "@ant-design/icons";
import { useAuthStore } from "../../stores/authStore";

const { Sider, Content } = Layout;

export default function AdminLayout() {
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);

  return (
    <Layout style={{ minHeight: "100vh" }}>
      <Sider theme="light" width={220} style={{ borderRight: "1px solid #f0f0f0" }}>
        <div style={{ padding: 16 }}>
          <Typography.Title level={5} style={{ margin: 0 }}>
            📚 知识库管理
          </Typography.Title>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            管理员：{user?.username}
          </Typography.Text>
        </div>
        <Menu
          mode="inline"
          defaultSelectedKeys={["documents"]}
          style={{ border: "none" }}
          items={[
            { key: "documents", icon: <DatabaseOutlined />, label: "文档管理" },
            { key: "stats", icon: <BarChartOutlined />, label: "统计与设置" },
          ]}
          onClick={({ key }) => {
            if (key === "documents") navigate("/admin");
            if (key === "stats") navigate("/admin/stats");
          }}
        />
      </Sider>
      <Layout>
        <Content style={{ padding: 20, background: "#f5f5f5" }}>
          <div style={{ display: "flex", justifyContent: "flex-end", marginBottom: 12 }}>
            <Space>
              <Button icon={<MessageOutlined />} onClick={() => navigate("/chat")}>
                返回问答
              </Button>
            </Space>
          </div>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  );
}
