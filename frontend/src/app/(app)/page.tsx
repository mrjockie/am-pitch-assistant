"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth";
import { Badge, Card, CardHeader, PageHeader } from "@/components/ui";
import { api, type Toolkit } from "@/lib/api";

const ROADMAP = [
  { phase: "Phase 1", title: "Knowledge base", desc: "Upload toolkits, tagging, search, ask the knowledge base", done: true },
  { phase: "Phase 2", title: "Research & confirmation", desc: "Pitch projects, problem statements with sources, solution mapping", done: true },
  { phase: "Phase 3", title: "Tailored solution & outputs", desc: "Integrated solution, PPTX deck, pitching script, ID/EN", done: true },
  { phase: "Phase 4", title: "Opportunity radar", desc: "Tenders and public signals per client and by keyword, scored, with alerts", done: true },
  { phase: "Phase 5", title: "Learning & management", desc: "Win/loss, ratings that improve later pitches, dashboard, usage", done: true },
];

export default function HomePage() {
  const { user } = useAuth();
  const [toolkits, setToolkits] = useState<Toolkit[] | null>(null);

  useEffect(() => {
    api.toolkits().then(setToolkits).catch(() => setToolkits([]));
  }, []);

  const searchable = toolkits?.filter((t) => t.searchable).length ?? 0;
  const processing = toolkits?.filter((t) => t.latest_version && ["uploaded", "processing"].includes(t.latest_version.status)).length ?? 0;
  const unconfirmed = toolkits?.filter((t) => t.searchable && !t.tags_confirmed).length ?? 0;

  return (
    <>
      <PageHeader title={`Welcome, ${user.name.split(" ")[0]}`} subtitle="Prepare client meetings grounded in our official product sales toolkits." />

      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Searchable toolkits" value={toolkits ? searchable : "…"} />
        <Stat label="Processing" value={toolkits ? processing : "…"} />
        <Stat label="Tags awaiting confirmation" value={toolkits ? unconfirmed : "…"} tone={unconfirmed ? "amber" : undefined} />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Start here" />
          <div className="space-y-3 px-5 py-4 text-sm">
            <Link href="/projects/new" className="block rounded-md border border-slate-200 p-3 hover:border-brand-500 hover:bg-brand-50/40">
              <p className="font-medium">Start a pitch project</p>
              <p className="text-slate-500">Enter a client name. Get sourced problem statements mapped to our products, then confirm what is relevant.</p>
            </Link>
            <Link href="/kb" className="block rounded-md border border-slate-200 p-3 hover:border-brand-500 hover:bg-brand-50/40">
              <p className="font-medium">Ask the knowledge base</p>
              <p className="text-slate-500">Ask about any product. Answers cite the toolkit page or slide they come from.</p>
            </Link>
            {user.role === "admin" && (
              <Link href="/admin/toolkits" className="block rounded-md border border-slate-200 p-3 hover:border-brand-500 hover:bg-brand-50/40">
                <p className="font-medium">Manage sales toolkits</p>
                <p className="text-slate-500">Upload PDF, PPTX, DOCX or XLSX toolkits, confirm tags, and manage versions.</p>
              </Link>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader title="Build roadmap" />
          <ol className="divide-y divide-slate-100">
            {ROADMAP.map((r) => (
              <li key={r.phase} className="flex items-start gap-3 px-5 py-3 text-sm">
                <span className="shrink-0 whitespace-nowrap"><Badge tone={r.done ? "green" : "gray"}>{r.phase}</Badge></span>
                <div>
                  <p className="font-medium">{r.title}</p>
                  <p className="text-slate-500">{r.desc}</p>
                </div>
              </li>
            ))}
          </ol>
        </Card>
      </div>
    </>
  );
}

function Stat({ label, value, tone }: { label: string; value: number | string; tone?: "amber" }) {
  return (
    <Card className="px-5 py-4">
      <p className="text-sm text-slate-500">{label}</p>
      <p className={`mt-1 text-3xl font-semibold ${tone === "amber" ? "text-amber-600" : ""}`}>{value}</p>
    </Card>
  );
}
