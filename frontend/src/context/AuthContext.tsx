import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { authApi, profileApi, tokenStorage } from "../api/client";
import type { RegisterPayload, StudentProfile } from "../types/auth";

interface AuthContextValue {
  profile: StudentProfile | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (payload: RegisterPayload) => Promise<void>;
  logout: () => Promise<void>;
  refreshProfile: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [profile, setProfile] = useState<StudentProfile | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);

  const refreshProfile = useCallback(async () => {
    const token = tokenStorage.getAccess();
    if (!token) {
      setProfile(null);
      return;
    }
    try {
      const data = await profileApi.get();
      setProfile(data);
    } catch {
      tokenStorage.clear();
      setProfile(null);
    }
  }, []);

  useEffect(() => {
    if (!tokenStorage.getAccess()) {
      setIsLoading(false);
      return;
    }
    refreshProfile().finally(() => setIsLoading(false));
  }, [refreshProfile]);

  const login = async (email: string, password: string) => {
    const tokens = await authApi.login(email, password);
    tokenStorage.setTokens(tokens);
    await refreshProfile();
  };

  const register = async (payload: RegisterPayload) => {
    const tokens = await authApi.register(payload);
    tokenStorage.setTokens(tokens);
    await refreshProfile();
  };

  const logout = async () => {
    try {
      await authApi.logout(tokenStorage.getRefresh());
    } catch {
      // Clear local session even if server token already expired
    } finally {
      tokenStorage.clear();
      setProfile(null);
    }
  };

  return (
    <AuthContext.Provider
      value={{
        profile,
        isAuthenticated: Boolean(profile),
        isLoading,
        login,
        register,
        logout,
        refreshProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside an AuthProvider");
  }
  return ctx;
}
