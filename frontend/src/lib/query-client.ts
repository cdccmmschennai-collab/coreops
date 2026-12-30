/** TanStack Query client factory with centralized 401 handling. */
import { MutationCache, QueryCache, QueryClient } from "@tanstack/react-query";

import { AppError } from "./api-client";
import { clearToken, setIdleNotice } from "./auth-storage";

/** Drop the local token and go to the login page. */
export function endSession({ idle }: { idle: boolean }): void {
  clearToken();
  if (typeof window !== "undefined" && window.location.pathname !== "/login") {
    if (idle) setIdleNotice();
    const next = encodeURIComponent(window.location.pathname);
    window.location.assign(`/login?next=${next}`);
  }
}

export function handleUnauthorized(error: unknown): void {
  if (error instanceof AppError && error.status === 401) {
    endSession({ idle: error.code === "session_idle" });
  }
}

export function makeQueryClient(): QueryClient {
  return new QueryClient({
    queryCache: new QueryCache({ onError: handleUnauthorized }),
    mutationCache: new MutationCache({ onError: handleUnauthorized }),
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        refetchOnWindowFocus: false,
        retry: (count, error) => {
          // Never retry 4xx; retry transient errors up to twice.
          if (error instanceof AppError && error.status >= 400 && error.status < 500) {
            return false;
          }
          return count < 2;
        },
      },
    },
  });
}
