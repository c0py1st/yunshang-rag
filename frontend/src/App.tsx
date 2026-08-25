/** 路由定义 */
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { App as AntApp } from "antd";
import LoginPage from "./pages/Login/LoginPage";
import ChatPage from "./pages/Chat/ChatPage";
import AdminLayout from "./pages/Admin/AdminLayout";
import DocumentsPage from "./pages/Admin/DocumentsPage";
import ChunksPage from "./pages/Admin/ChunksPage";
import StatsPage from "./pages/Admin/StatsPage";
import { RequireAdmin, RequireAuth } from "./utils/guards";
import { useAuthStore } from "./stores/authStore";

function HomeRedirect() {
  const user = useAuthStore((s) => s.user);
  return <Navigate to={user?.is_admin ? "/admin" : "/chat"} replace />;
}

export default function App() {
  return (
    <AntApp>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/" element={<HomeRedirect />} />
          <Route
            path="/chat"
            element={
              <RequireAuth>
                <ChatPage />
              </RequireAuth>
            }
          />
          <Route
            path="/admin"
            element={
              <RequireAuth>
                <RequireAdmin>
                  <AdminLayout />
                </RequireAdmin>
              </RequireAuth>
            }
          >
            <Route index element={<DocumentsPage />} />
            <Route path="documents/:id/chunks" element={<ChunksPage />} />
            <Route path="stats" element={<StatsPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AntApp>
  );
}
