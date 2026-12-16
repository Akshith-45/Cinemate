import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { fetchCurrentUser, logout as logoutRequest, refreshSession } from "../api/authApi";
import { invalidateApiCache } from "../api/client";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [authError, setAuthError] = useState(null);

  const loadSession = useCallback(async () => {
    setLoading(true);
    setAuthError(null);
    try {
      const response = await fetchCurrentUser();
      setUser(response.data.user);
      if (response.data.session?.needs_refresh) {
        await refreshSession();
      }
    } catch (error) {
      if (error.status !== 401) {
        setAuthError(error.message);
      }
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSession();
  }, [loadSession]);

  const setAuthenticatedUser = useCallback((nextUser) => {
    invalidateApiCache();
    setUser(nextUser);
    setAuthError(null);
  }, []);

  const signOut = useCallback(async () => {
    try {
      await logoutRequest();
    } finally {
      invalidateApiCache();
      setUser(null);
    }
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        authError,
        isAuthenticated: Boolean(user),
        setAuthenticatedUser,
        reloadSession: loadSession,
        signOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider.");
  }
  return ctx;
}

export function useOptionalAuth() {
  return useContext(AuthContext) || { isAuthenticated: false, user: null };
}
