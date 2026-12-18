"use client";

import { useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, type Role, type User } from "@/lib/api";
import { Spinner } from "@/components/ui";

interface AuthState {
  user: User;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <RequireAuth>");
  return ctx;
}

/** Loads the signed-in user; sends visitors without a session to /login. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);

  useEffect(() => {
    api.me().then(setUser).catch(() => router.replace("/login"));
  }, [router]);

  if (!user) {
    return (
      <div className="flex min-h-screen items-center justify-center text-slate-400">
        <Spinner className="h-6 w-6" />
      </div>
    );
  }

  const logout = async () => {
    await api.logout().catch(() => undefined);
    // Full page load on purpose: drop every piece of client state from this session.
    window.location.replace("/login");
  };

  return <AuthContext.Provider value={{ user, logout }}>{children}</AuthContext.Provider>;
}

/** Shows children only to the given roles; others see a short notice. */
export function RoleGate({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { user } = useAuth();
  if (!roles.includes(user.role)) {
    return (
      <div className="rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
        This page is only available to: {roles.join(", ")}.
      </div>
    );
  }
  return <>{children}</>;
}
