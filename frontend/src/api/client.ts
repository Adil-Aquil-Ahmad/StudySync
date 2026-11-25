import axios from "axios";
import type { AxiosError, InternalAxiosRequestConfig } from "axios";

const baseURL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

const client = axios.create({ baseURL });

client.interceptors.request.use((config) => {
  const token = localStorage.getItem("access_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

/** Requests we've already retried once, so a persistent 401 can't loop forever. */
type RetriableConfig = InternalAxiosRequestConfig & { _retried?: boolean };

/**
 * A 401 on these is a genuine credential failure, not an expired access token -
 * refreshing would be meaningless and, for /auth/refresh itself, recursive.
 */
const NO_REFRESH_PATHS = [
  "/auth/login",
  "/auth/signup",
  "/auth/refresh",
  // A wrong parent override code also answers 401. Treating that as an expired
  // session would wipe the tokens and log the student out mid-lock.
  "/study-lock/unlock",
];

/**
 * In-flight refresh, shared by every request that 401s at the same time. Without
 * this, a page that fires five queries on mount would send five refresh calls and
 * four of them would fail against an already-rotated refresh token.
 */
let refreshPromise: Promise<string> | null = null;

function forceLogout() {
  localStorage.removeItem("access_token");
  localStorage.removeItem("refresh_token");
  if (window.location.pathname !== "/login") {
    window.location.href = "/login";
  }
}

async function refreshAccessToken(): Promise<string> {
  const refreshToken = localStorage.getItem("refresh_token");
  if (!refreshToken) {
    throw new Error("No refresh token stored");
  }

  // Bare axios on purpose: no Authorization header and no interceptors, so an
  // expired access token can't taint the call and a 401 here can't recurse.
  const { data } = await axios.post<{ access_token: string; refresh_token: string }>(
    `${baseURL}/auth/refresh`,
    { refresh_token: refreshToken },
  );

  localStorage.setItem("access_token", data.access_token);
  localStorage.setItem("refresh_token", data.refresh_token);
  return data.access_token;
}

client.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const config = error.config as RetriableConfig | undefined;

    if (error.response?.status !== 401 || !config) {
      return Promise.reject(error);
    }

    const url = config.url ?? "";
    if (NO_REFRESH_PATHS.some((path) => url.includes(path))) {
      return Promise.reject(error);
    }

    if (config._retried) {
      forceLogout();
      return Promise.reject(error);
    }
    config._retried = true;

    try {
      if (!refreshPromise) {
        refreshPromise = refreshAccessToken().finally(() => {
          refreshPromise = null;
        });
      }
      const accessToken = await refreshPromise;
      config.headers.Authorization = `Bearer ${accessToken}`;
      return await client(config);
    } catch {
      // The refresh token is gone or expired - this is a real logout.
      forceLogout();
      return Promise.reject(error);
    }
  },
);

export default client;
