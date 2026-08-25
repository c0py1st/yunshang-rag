/** 认证 API */
import { api } from "./axios";
import type { LoginResponse, User } from "../types";

export const authApi = {
  login: (username: string, password: string) =>
    api.post<LoginResponse>("/auth/login", { username, password }).then((r) => r.data),

  register: (username: string, password: string) =>
    api.post<LoginResponse>("/auth/register", { username, password }).then((r) => r.data),

  changePassword: (old_password: string, new_password: string) =>
    api.post("/auth/change-password", { old_password, new_password }).then((r) => r.data),

  me: () => api.get<User>("/auth/me").then((r) => r.data),

  logout: () => api.post("/auth/logout").then((r) => r.data),
};
