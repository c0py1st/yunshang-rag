/** axios 实例：JWT 注入 + 401 自动刷新重试 */
import axios, { AxiosError, InternalAxiosRequestConfig } from "axios";
import { useAuthStore } from "../stores/authStore";

export const api = axios.create({
  baseURL: "/api",
  timeout: 60000,
});

api.interceptors.request.use((config) => {
  const token = useAuthStore.getState().accessToken;
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// 401 -> 尝试 refresh 一次 -> 重放原请求；refresh 失败 -> 登出跳登录
api.interceptors.response.use(
  (resp) => resp,
  async (error: AxiosError) => {
    const original = error.config as (InternalAxiosRequestConfig & { _retried?: boolean }) | undefined;
    // 登录/注册/刷新接口本身的 401 是正常业务错误（如密码错误），不触发自动刷新，避免整页跳转刷新
    const isAuthEndpoint =
      (original?.url ?? "").includes("/auth/login") ||
      (original?.url ?? "").includes("/auth/register") ||
      (original?.url ?? "").includes("/auth/refresh");
    if (error.response?.status === 401 && original && !original._retried && !isAuthEndpoint) {
      original._retried = true;
      const auth = useAuthStore.getState();
      if (auth.refreshToken) {
        try {
          const { data } = await axios.post("/api/auth/refresh", {
            refresh_token: auth.refreshToken,
          });
          auth.setTokens(data.access_token, data.refresh_token);
          original.headers.Authorization = `Bearer ${data.access_token}`;
          return api(original);
        } catch {
          auth.logout();
          window.location.href = "/login";
        }
      } else {
        auth.logout();
        window.location.href = "/login";
      }
    }
    return Promise.reject(error);
  }
);

/** 提取后端统一错误格式 {code, message} */
export function errMsg(e: unknown, fallback = "请求失败，请稍后重试"): string {
  if (axios.isAxiosError(e)) {
    const detail = (e.response?.data as any)?.detail;
    if (typeof detail === "string") return detail;
    if (detail?.message) return detail.message;
    if (Array.isArray(detail) && detail[0]?.msg) return detail[0].msg;
    return e.message || fallback;
  }
  return fallback;
}
