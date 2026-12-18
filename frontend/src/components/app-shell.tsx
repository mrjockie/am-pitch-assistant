"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense, useCallback, useEffect, useState, type ReactNode } from "react";
import { RequireAuth, useAuth } from "@/components/auth";
import { Button, ErrorNote, Input, Label, Modal, cx } from "@/components/ui";
import { api, formatDate, type AppNotification, type Role } from "@/lib/api";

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
      { href: "/projects", label: "Pitch projects", roles: ["admin", "am", "manager"] },
      { href: "/radar", label: "Opportunity radar", roles: ["admin", "am", "manager"] },
      { href: "/dashboard", label: "Dashboard", roles: ["admin", "am", "manager"] },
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
      { href: "/admin/quality", label: "Prompt quality", roles: ["admin"] },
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

/** In-app alerts (Phase 4: new high-scoring radar signals). Polls the unread count every 30 seconds. */
function NotificationBell() {
  const pathname = usePathname();
  const [count, setCount] = useState(0);
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<AppNotification[] | null>(null);

  const refresh = useCallback(() => {
    api.unreadCount().then((r) => setCount(r.count)).catch(() => undefined);
  }, []);
  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 30000);
    return () => clearInterval(t);
  }, [refresh, pathname]);

  const toggle = () => {
    if (!open) api.notifications().then(setItems).catch(() => setItems([]));
    setOpen(!open);
  };
  const markAll = () => api.markNotificationsRead().then(() => {
    setCount(0);
    setItems((xs) => xs?.map((n) => ({ ...n, read_at: n.read_at ?? new Date().toISOString() })) ?? null);
  });

  return (
    <div className="relative border-b border-slate-200 px-3 py-2">
      <button onClick={toggle} className="flex w-full items-center justify-between rounded-md px-2 py-1.5 text-sm text-slate-700 hover:bg-slate-100" aria-label={`Alerts, ${count} unread`}>
        <span className="flex items-center gap-2">
          <svg className="h-4 w-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
            <path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0" />
          </svg>
          Alerts
        </span>
        {count > 0 && <span className="rounded-full bg-brand-600 px-1.5 text-[11px] font-semibold text-white">{count}</span>}
      </button>
      {open && (
        <div className="absolute left-full top-0 z-40 ml-2 w-96 rounded-lg border border-slate-200 bg-white shadow-xl">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2.5">
            <p className="text-sm font-semibold">Alerts</p>
            <div className="flex gap-3 text-xs">
              {count > 0 && <button onClick={markAll} className="text-sky-700 hover:underline">Mark all read</button>}
              <button onClick={() => setOpen(false)} className="text-slate-400 hover:text-slate-600" aria-label="Close alerts">✕</button>
            </div>
          </div>
          <ul className="max-h-96 divide-y divide-slate-100 overflow-y-auto">
            {items === null ? (
              <li className="px-4 py-3 text-sm text-slate-400">Loading…</li>
            ) : items.length === 0 ? (
              <li className="px-4 py-3 text-sm text-slate-500">No alerts yet. Saved radar searches alert you here when they find high-scoring signals.</li>
            ) : (
              items.map((n) => (
                <li key={n.id} className={cx("px-4 py-3", !n.read_at && "bg-sky-50/60")}>
                  <Link
                    href={n.link ?? "/radar"}
                    onClick={() => {
                      setOpen(false);
                      if (!n.read_at) api.markNotificationsRead([n.id]).then(refresh);
                    }}
                    className="block"
                  >
                    <p className="text-sm font-medium text-slate-900">{n.title}</p>
                    {n.body && <p className="mt-0.5 whitespace-pre-line text-xs text-slate-600">{n.body}</p>}
                    <p className="mt-1 text-[11px] text-slate-400">{formatDate(n.created_at, true)}</p>
                  </Link>
                </li>
              ))
            )}
          </ul>
        </div>
      )}
    </div>
  );
}

function PasswordModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const close = () => {
    setCurrent("");
    setNext("");
    setAgain("");
    setError(null);
    setDone(false);
    onClose();
  };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (next !== again) return setError("The new passwords do not match");
    setBusy(true);
    setError(null);
    try {
      await api.changePassword(current, next);
      setDone(true);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open={open} onClose={close} title="Change password">
      {done ? (
        <div className="space-y-4">
          <p className="text-sm text-slate-700">Your password has been changed. Use the new one next time you sign in.</p>
          <div className="flex justify-end"><Button onClick={close}>Close</Button></div>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          <div><Label>Current password</Label><Input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} required /></div>
          <div><Label hint="at least 8 characters">New password</Label><Input type="password" autoComplete="new-password" minLength={8} value={next} onChange={(e) => setNext(e.target.value)} required /></div>
          <div><Label>New password again</Label><Input type="password" autoComplete="new-password" minLength={8} value={again} onChange={(e) => setAgain(e.target.value)} required /></div>
          <ErrorNote error={error} />
          <div className="flex justify-end"><Button type="submit" loading={busy}>Change password</Button></div>
        </form>
      )}
    </Modal>
  );
}

function UserBox() {
  const { user, logout } = useAuth();
  const [pwOpen, setPwOpen] = useState(false);
  const roleLabel = { admin: "Admin / Product team", am: "Account Manager", manager: "Manager" }[user.role];
  return (
    <div className="border-t border-slate-200 px-4 py-3">
      <p className="truncate text-sm font-medium text-slate-800">{user.name}</p>
      <p className="truncate text-xs text-slate-500">{roleLabel}</p>
      <div className="mt-2 flex gap-3">
        <button onClick={() => setPwOpen(true)} className="text-xs text-slate-500 hover:text-brand-600">
          Change password
        </button>
        <button onClick={logout} className="text-xs text-slate-500 hover:text-brand-600">
          Sign out
        </button>
      </div>
      <PasswordModal open={pwOpen} onClose={() => setPwOpen(false)} />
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
            <NotificationBell />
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
