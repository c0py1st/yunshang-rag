/** 路由守卫：RequireAuth（需登录）/ RequireAdmin（需管理员） */
import { Navigate, useLocation } from "react-router-dom";
import { Result, Button } from "antd";
import { useAuthStore } from "../stores/authStore";
import { Link } from "react-router-dom";
import type { ReactNode } from "react";

export function RequireAuth({ children }: { children: ReactNode }) {
  const accessToken = useAuthStore((s) => s.accessToken);
  const location = useLocation();
  if (!accessToken) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }
  return <>{children}</>;
}

export function RequireAdmin({ children }: { children: ReactNode }) {
  const user = useAuthStore((s) => s.user);
  if (!user?.is_admin) {
    return (
      <Result
        status="403"
        title="403"
        subTitle="抱歉，您没有权限访问此页面"
        extra={
          <Link to="/chat">
            <Button type="primary">返回问答</Button>
          </Link>
        }
      />
    );
  }
  return <>{children}</>;
}
