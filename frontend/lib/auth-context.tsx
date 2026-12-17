"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { api, ApiError, AuthUser, tokenStore } from "./api";

interface AuthContextValue {
  user: AuthUser | null;
  loading: boolean;
  logout: () => void;
  refreshUser: () => void;
}

const AuthContext = createContext<AuthContextValue>({
  user: null,
  loading: true,
  logout: () => {},
  refreshUser: () => {},
});

export function useAuth() {
  return useContext(AuthContext);
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(true);
  const router = useRouter();
  const pathname = usePathname();

  const load = useCallback(() => {
    if (!tokenStore.get()) {
      setUser(null);
      setLoading(false);
      if (pathname !== "/login") router.replace("/login");
      return;
    }
    api
      .me()
      .then((u) => {
        setUser(u);
        setLoading(false);
      })
      .catch((e: ApiError) => {
        setUser(null);
        setLoading(false);
        if (e.status === 401 && pathname !== "/login") router.replace("/login");
      });
  }, [pathname, router]);

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pathname]);

  const logout = () => {
    tokenStore.clear();
    setUser(null);
    router.replace("/login");
  };

  return (
    <AuthContext.Provider value={{ user, loading, logout, refreshUser: load }}>{children}</AuthContext.Provider>
  );
}
