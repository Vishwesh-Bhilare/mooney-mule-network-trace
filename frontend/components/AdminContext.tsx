"use client";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, msg } from "@/lib/api";

type Ctx = {
  admin: string | null; token: string | null;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
};
const C = createContext<Ctx | null>(null);
const KEY = "trace.admin_token";

export function AdminProvider({ children }: { children: ReactNode }) {
  const [admin, setAdmin] = useState<string | null>(null);
  const [token, setToken] = useState<string | null>(null);

  // restore a saved token and verify it with the API
  useEffect(() => {
    const saved = localStorage.getItem(KEY);
    if (!saved) return;
    api.adminMe(saved)
      .then((me) => { setToken(saved); setAdmin(me.username); })
      .catch(() => localStorage.removeItem(KEY));
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const r = await api.adminLogin(username, password).catch((e) => { throw new Error(msg(e)); });
    localStorage.setItem(KEY, r.access_token);
    setToken(r.access_token);
    setAdmin(r.username);
  }, []);

  const logout = useCallback(() => {
    localStorage.removeItem(KEY);
    setToken(null);
    setAdmin(null);
  }, []);

  return <C.Provider value={{ admin, token, login, logout }}>{children}</C.Provider>;
}

export function useAdmin() {
  const v = useContext(C);
  if (!v) throw new Error("useAdmin must be used inside AdminProvider");
  return v;
}
