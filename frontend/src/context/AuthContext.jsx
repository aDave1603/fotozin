import { createContext, useCallback, useContext, useEffect, useState } from "react";
import apiClient, { TOKEN_STORAGE_KEYS } from "../api/client";

const AuthContext = createContext(null);

export function getDashboardPathForRole(role) {
  switch (role) {
    case "super_admin":
      return "/admin";
    case "photographer":
      return "/photographer";
    default:
      return "/login";
  }
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const persistAuthPayload = useCallback((data) => {
    localStorage.setItem(TOKEN_STORAGE_KEYS.ACCESS, data.access);
    localStorage.setItem(TOKEN_STORAGE_KEYS.REFRESH, data.refresh);
    setUser(data.user);
    return data.user;
  }, []);

  const clearAuth = useCallback(() => {
    localStorage.removeItem(TOKEN_STORAGE_KEYS.ACCESS);
    localStorage.removeItem(TOKEN_STORAGE_KEYS.REFRESH);
    setUser(null);
  }, []);

  const fetchMe = useCallback(async () => {
    const token = localStorage.getItem(TOKEN_STORAGE_KEYS.ACCESS);
    if (!token) {
      setLoading(false);
      return null;
    }
    try {
      const { data } = await apiClient.get("/api/accounts/profile/");
      setUser(data);
      return data;
    } catch {
      clearAuth();
      return null;
    } finally {
      setLoading(false);
    }
  }, [clearAuth]);

  useEffect(() => {
    fetchMe();
  }, [fetchMe]);

  const login = async (email, password) => {
    const { data } = await apiClient.post("/api/accounts/login/", { email, password });
    return persistAuthPayload(data);
  };

  const registerPhotographer = async (payload) => {
    const { data } = await apiClient.post("/api/accounts/register/", payload);
    return persistAuthPayload(data);
  };

  const updateStudio = async (payload) => {
    const { data } = await apiClient.patch("/api/accounts/studio/", payload);
    setUser((prev) => (prev ? { ...prev, studio: data } : prev));
    return data;
  };

  const logout = async () => {
    const refresh = localStorage.getItem(TOKEN_STORAGE_KEYS.REFRESH);
    try {
      if (refresh) {
        await apiClient.post("/api/accounts/logout/", { refresh });
      }
    } catch {
      // Ignore blacklist failure if token already expired
    } finally {
      clearAuth();
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: Boolean(user),
        loading,
        login,
        registerPhotographer,
        updateStudio,
        refreshProfile: fetchMe,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
