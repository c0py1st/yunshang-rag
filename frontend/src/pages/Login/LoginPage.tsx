/** 登录 / 注册页 */
import { useState } from "react";
import { Button, Card, Form, Input, Modal, Tabs, Typography, App } from "antd";
import { LockOutlined, UserOutlined } from "@ant-design/icons";
import { useNavigate } from "react-router-dom";
import { authApi } from "../../api/auth";
import { useAuthStore } from "../../stores/authStore";

const { Title, Text } = Typography;

export default function LoginPage() {
  const [tab, setTab] = useState<"login" | "register">("login");
  const [loading, setLoading] = useState(false);
  const [forceUser, setForceUser] = useState<{ username: string; password: string } | null>(null);
  const navigate = useNavigate();
  const setAuth = useAuthStore((s) => s.setAuth);
  const { message } = App.useApp();

  const doAuth = async (username: string, password: string) => {
    setLoading(true);
    try {
      const data = await authApi.login(username, password);
      setAuth(data.access_token, data.refresh_token, data.user);
      if (data.user.must_change_password) {
        setForceUser({ username, password });
      } else {
        message.success("登录成功");
        navigate(data.user.is_admin ? "/admin" : "/chat", { replace: true });
      }
    } catch (e: any) {
      message.error(e?.response?.data?.detail?.message ?? e?.response?.data?.detail ?? "登录失败");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div
      style={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background: "linear-gradient(135deg, #667eea 0%, #764ba2 100%)",
      }}
    >
      <Card style={{ width: 400, borderRadius: 12, boxShadow: "0 8px 32px rgba(0,0,0,.2)" }}>
        <div style={{ textAlign: "center", marginBottom: 24 }}>
          <Title level={3} style={{ marginBottom: 4 }}>
            🛒 云商知识库问答系统
          </Title>
          <Text type="secondary">基于 LangChain 的电商商品智能客服</Text>
        </div>

        <Tabs
          activeKey={tab}
          onChange={(k) => setTab(k as any)}
          centered
          items={[
            {
              key: "login",
              label: "登录",
              children: (
                <Form onFinish={({ username, password }) => doAuth(username, password)} size="large">
                  <Form.Item name="username" rules={[{ required: true, message: "请输入用户名" }]}>
                    <Input prefix={<UserOutlined />} placeholder="用户名" autoComplete="username" />
                  </Form.Item>
                  <Form.Item name="password" rules={[{ required: true, message: "请输入密码" }]}>
                    <Input.Password prefix={<LockOutlined />} placeholder="密码" autoComplete="current-password" />
                  </Form.Item>
                  <Button type="primary" htmlType="submit" block loading={loading}>
                    登 录
                  </Button>
                </Form>
              ),
            },
            {
              key: "register",
              label: "注册",
              children: (
                <Form
                  onFinish={async ({ username, password }) => {
                    setLoading(true);
                    try {
                      const data = await authApi.register(username, password);
                      setAuth(data.access_token, data.refresh_token, data.user);
                      message.success("注册成功");
                      navigate("/chat", { replace: true });
                    } catch (e: any) {
                      const detail = e?.response?.data?.detail;
                      message.error(
                        Array.isArray(detail) ? detail[0]?.msg : detail?.message ?? "注册失败"
                      );
                    } finally {
                      setLoading(false);
                    }
                  }}
                  size="large"
                >
                  <Form.Item
                    name="username"
                    rules={[
                      { required: true, message: "请输入用户名" },
                      { min: 2, max: 50, message: "用户名 2-50 字符" },
                      { pattern: /^[a-zA-Z0-9_-]+$/, message: "仅支持字母、数字、下划线、连字符" },
                    ]}
                  >
                    <Input prefix={<UserOutlined />} placeholder="用户名" />
                  </Form.Item>
                  <Form.Item
                    name="password"
                    rules={[
                      { required: true, message: "请输入密码" },
                      { min: 8, message: "密码至少 8 位" },
                      {
                        validator: (_, v) =>
                          v && /[a-zA-Z]/.test(v) && /\d/.test(v)
                            ? Promise.resolve()
                            : Promise.reject(new Error("密码需同时包含字母和数字")),
                      },
                    ]}
                  >
                    <Input.Password prefix={<LockOutlined />} placeholder="密码（≥8位，含字母和数字）" />
                  </Form.Item>
                  <Button type="primary" htmlType="submit" block loading={loading}>
                    注 册
                  </Button>
                </Form>
              ),
            },
          ]}
        />
      </Card>

      <ForcePasswordModal
        username={forceUser?.username ?? ""}
        password={forceUser?.password ?? ""}
        open={!!forceUser}
        onCancel={() => {
          useAuthStore.getState().logout();
          setForceUser(null);
        }}
        onSuccess={() => {
          message.success("密码修改成功，请重新登录");
          setForceUser(null);
          navigate("/login");
        }}
      />
    </div>
  );
}

/** 首次登录强制改密弹窗（管理员 admin/123456 场景） */
function ForcePasswordModal({
  open,
  username,
  password,
  onCancel,
  onSuccess,
}: {
  open: boolean;
  username: string;
  password: string;
  onCancel: () => void;
  onSuccess: () => void;
}) {
  const [loading, setLoading] = useState(false);
  const { message } = App.useApp();

  return (
    <Modal open={open} title="首次登录须修改密码" closable={false} footer={null} width={420}>
      <Text type="secondary" style={{ display: "block", marginBottom: 16 }}>
        出于安全考虑，系统管理员首次登录必须设置新密码（需 ≥8 位且包含字母和数字）。
      </Text>
      <Form
        size="large"
        onFinish={async ({ new_password }) => {
          setLoading(true);
          try {
            await authApi.changePassword(password, new_password);
            // 修改密码后旧 token 失效，重新登录
            await useAuthStore.getState().logout();
            onSuccess();
          } catch (e: any) {
            message.error(e?.response?.data?.detail?.message ?? "修改失败");
          } finally {
            setLoading(false);
          }
        }}
      >
        <Form.Item
          name="new_password"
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
          <Input.Password prefix={<LockOutlined />} placeholder="新密码" />
        </Form.Item>
        <Form.Item
          name="confirm"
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
          <Input.Password prefix={<LockOutlined />} placeholder="确认新密码" />
        </Form.Item>
        <Button type="primary" htmlType="submit" block loading={loading}>
          确认修改
        </Button>
      </Form>
    </Modal>
  );
}
