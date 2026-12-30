import { api } from "@/lib/api-client";
import type { ChangePasswordBody, Me, SessionStatus, TokenResponse } from "@/types/api";

import type { LoginInput } from "./schemas";

export const authApi = {
  login: (input: LoginInput) => api.post<TokenResponse>("/auth/login", input),
  logout: () => api.post<void>("/auth/logout"),
  me: () => api.get<Me>("/auth/me"),
  /** Restarts the idle countdown. Call only on real user input, never on a timer. */
  heartbeat: () => api.post<SessionStatus>("/auth/heartbeat"),
  changePassword: (body: ChangePasswordBody) =>
    api.post<void>("/auth/change-password", body),
};
