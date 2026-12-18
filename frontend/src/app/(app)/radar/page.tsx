"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth";
import { RadarSearchForm } from "@/components/radar-search-form";
import { Badge, Button, Card, EmptyState, ErrorNote, Modal, PageHeader } from "@/components/ui";
import { api, formatDate, type RadarSearch } from "@/lib/api";

function scheduleLabel(s: RadarSearch): string {
  return s.schedule === "off" ? "Manual" : s.schedule === "daily" ? "Daily" : "Weekly";
}

export default function RadarPage() {
  const { user } = useAuth();
  const router = useRouter();
  const [searches, setSearches] = useState<RadarSearch[] | null>(null);
  const [mine, setMine] = useState(false);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.radarSearches(mine).then(setSearches).catch((e) => setError(e.message));
  }, [mine]);

  return (
    <div>
      <PageHeader
        title="Opportunity radar"
        subtitle="Watch a client, or discover new ones, through public signals: tenders, regulation, expansion, digital programmes, news and hiring. Every signal links to its source and is scored against our products."
        action={<Button onClick={() => setOpen(true)}>New search</Button>}
      />
      {user.role !== "am" && (
        <label className="mb-3 flex items-center gap-2 text-sm text-slate-600">
          <input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> Only my searches
        </label>
      )}
      <ErrorNote error={error} />
      {searches === null ? (
        <p className="text-sm text-slate-400">Loading…</p>
      ) : searches.length === 0 ? (
        <EmptyState title="No saved searches yet">Watch a client by name, or discover organisations by keyword and industry.</EmptyState>
      ) : (
        <Card className="overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-2.5">Search</th>
                <th className="px-4 py-2.5">Signals</th>
                <th className="px-4 py-2.5">Top score</th>
                <th className="px-4 py-2.5">Schedule</th>
                {user.role !== "am" && <th className="px-4 py-2.5">Owner</th>}
                <th className="px-4 py-2.5">Last run</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {searches.map((s) => (
                <tr key={s.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3">
                    <Link href={`/radar/${s.id}`} className="font-medium text-slate-900 hover:text-brand-600">
                      {s.name}
                    </Link>
                    <div className="text-xs text-slate-500">
                      {s.mode === "client" ? "Client watch" : "Discovery"}
                      {s.industry && <> · {s.industry}</>}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-slate-600">
                    {s.signal_count}
                    {s.new_count > 0 && <span className="ml-2"><Badge tone="blue">{s.new_count} new</Badge></span>}
                  </td>
                  <td className="px-4 py-3 text-slate-600">{s.top_score ?? "—"}</td>
                  <td className="px-4 py-3 text-slate-600">{scheduleLabel(s)}</td>
                  {user.role !== "am" && <td className="px-4 py-3 text-slate-600">{s.owner_name}</td>}
                  <td className="px-4 py-3 text-slate-500">
                    {s.job && ["queued", "running"].includes(s.job.status) ? "Running…" : formatDate(s.last_run_at, true)}
                    {s.last_run_summary?.error && <div className="text-xs text-brand-700">Last run failed</div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      <Modal open={open} onClose={() => setOpen(false)} title="New radar search">
        <RadarSearchForm onSaved={(s) => router.push(`/radar/${s.id}`)} />
      </Modal>
    </div>
  );
}
