import axios from "axios";

const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

if (import.meta.env.PROD && !import.meta.env.VITE_API_BASE_URL) {
  throw new Error("VITE_API_BASE_URL must be configured for production.");
}
export const TOKEN_STORAGE_KEYS = {
  ACCESS: "fotozin_access_token",
  REFRESH: "fotozin_refresh_token",
};

const apiClient = axios.create({
  baseURL: API_BASE_URL,
});

apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_STORAGE_KEYS.ACCESS);
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

let refreshPromise = null;

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    if (
      error.response?.status === 401 &&
      !originalRequest._retry &&
      !originalRequest.url?.includes("/accounts/login/") &&
      !originalRequest.url?.includes("/accounts/token/refresh/")
    ) {
      const refreshToken = localStorage.getItem(TOKEN_STORAGE_KEYS.REFRESH);
      if (!refreshToken) {
        return Promise.reject(error);
      }

      originalRequest._retry = true;
      try {
        if (!refreshPromise) {
          refreshPromise = axios
            .post(`${API_BASE_URL}/api/accounts/token/refresh/`, {
              refresh: refreshToken,
            })
            .finally(() => {
              refreshPromise = null;
            });
        }
        const { data } = await refreshPromise;
        localStorage.setItem(TOKEN_STORAGE_KEYS.ACCESS, data.access);
        if (data.refresh) {
          localStorage.setItem(TOKEN_STORAGE_KEYS.REFRESH, data.refresh);
        }
        originalRequest.headers.Authorization = `Bearer ${data.access}`;
        return apiClient(originalRequest);
      } catch (refreshError) {
        localStorage.removeItem(TOKEN_STORAGE_KEYS.ACCESS);
        localStorage.removeItem(TOKEN_STORAGE_KEYS.REFRESH);
        return Promise.reject(refreshError);
      }
    }
    return Promise.reject(error);
  }
);

export default apiClient;
