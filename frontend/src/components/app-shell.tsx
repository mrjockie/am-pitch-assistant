"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, type ReactNode } from "react";
import { RequireAuth, useAuth } from "@/components/auth";
import { cx } from "@/components/ui";
import type { Role } from "@/lib/api";

interface NavItem {
  href: string;
  label: string;
  roles: Role[];
  soon?: string;
}

const NAV: { section: string; items: NavItem[] }[] = [
  {
    section: "Account Manager",
    items: [
      { href: "/", label: "Home", roles: ["admin", "am", "manager"] },
      { href: "/kb", label: "Ask the knowledge base", roles: ["admin", "am", "manager"] },
      { href: "#", label: "Pitch projects", roles: ["admin", "am", "manager"], soon: "Phase 2" },
      { href: "#", label: "Opportunity radar", roles: ["admin", "am", "manager"], soon: "Phase 4" },
    ],
  },
  {
    section: "Admin",
    items: [
      { href: "/admin/toolkits", label: "Sales toolkits", roles: ["admin"] },
      { href: "/admin/glossary", label: "Glossary", roles: ["admin"] },
      { href: "/admin/templates", label: "Deck templates", roles: ["admin"] },
      { href: "/admin/users", label: "Users", roles: ["admin"] },
      { href: "/admin/activity", label: "Jobs & LLM log", roles: ["admin"] },
    ],
  },
];

function NavLinks() {
  const pathname = usePathname();
  const { user } = useAuth();
  return (
    <nav className="flex-1 space-y-6 px-3 py-4">
      {NAV.map((group) => {
        const items = group.items.filter((i) => i.roles.includes(user.role));
        if (!items.length) return null;
        return (
          <div key={group.section}>
            <p className="px-2 pb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">{group.section}</p>
            {items.map((item) => {
              if (item.soon) {
                return (
                  <span key={item.label} className="flex items-center justify-between rounded-md px-2 py-1.5 text-sm text-slate-400">
                    {item.label}
                    <span className="rounded bg-slate-100 px-1.5 text-[10px] text-slate-500">{item.soon}</span>
                  </span>
                );
              }
              const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={cx(
                    "block rounded-md px-2 py-1.5 text-sm",
                    active ? "bg-brand-50 font-medium text-brand-700" : "text-slate-700 hover:bg-slate-100",
                  )}
                >
                  {item.label}
                </Link>
              );
            })}
          </div>
        );
      })}
    </nav>
  );
}

function UserBox() {
  const { user, logout } = useAuth();
  const roleLabel = { admin: "Admin / Product team", am: "Account Manager", manager: "Manager" }[user.role];
  return (
    <div className="border-t border-slate-200 px-4 py-3">
      <p className="truncate text-sm font-medium text-slate-800">{user.name}</p>
      <p className="truncate text-xs text-slate-500">{roleLabel}</p>
      <button onClick={logout} className="mt-2 text-xs text-slate-500 hover:text-brand-600">
        Sign out
      </button>
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <RequireAuth>
      <div className="flex min-h-screen">
        <aside className="sticky top-0 flex h-screen w-60 shrink-0 flex-col border-r border-slate-200 bg-white">
          <Link href="/" className="flex items-center gap-2 border-b border-slate-200 px-4 py-4">
            <span className="flex h-7 w-7 items-center justify-center rounded-md bg-brand-600 text-xs font-bold text-white">AM</span>
            <span className="text-sm font-semibold leading-tight">
              AM Pitch
              <br />
              Assistant
            </span>
          </Link>
          <Suspense fallback={<div className="flex-1" />}>
            <NavLinks />
          </Suspense>
          <UserBox />
        </aside>
        <main className="min-w-0 flex-1 px-8 py-8">
          <div className="mx-auto max-w-6xl">{children}</div>
        </main>
      </div>
    </RequireAuth>
  );
}
