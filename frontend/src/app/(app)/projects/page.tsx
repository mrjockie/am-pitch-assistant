"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth";
import { OutcomeBadge } from "@/components/outcome-card";
import { ProjectStatusBadge } from "@/components/project-status";
import { Button, Card, EmptyState, ErrorNote, PageHeader } from "@/components/ui";
import { api, formatDate, type Project } from "@/lib/api";

export default function ProjectsPage() {
  const { user } = useAuth();
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [mine, setMine] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.projects(mine).then(setProjects).catch((e) => setError(e.message));
  }, [mine]);

  return (
    <div>
      <PageHeader
        title="Pitch projects"
        subtitle="Start from a client name. The assistant researches the client, proposes problem statements with sources, and maps them to our products. You confirm what is relevant."
        action={
          <Link href="/projects/new">
            <Button>New pitch project</Button>
          </Link>
        }
      />
      {user.role !== "am" && (
        <label className="mb-3 flex items-center gap-2 text-sm text-slate-600">
          <input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> Only my projects
        </label>
      )}
      <ErrorNote error={error} />
      {projects === null ? (
        <p className="text-sm text-slate-400">Loading…</p>
      ) : projects.length === 0 ? (
        <EmptyState title="No pitch projects yet">Create one with just the client&apos;s name to get started.</EmptyState>
      ) : (
        <Card className="overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-2.5">Client</th>
                <th className="px-4 py-2.5">Persona</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Problems</th>
                <th className="px-4 py-2.5">Outcome</th>
                {user.role !== "am" && <th className="px-4 py-2.5">Owner</th>}
                <th className="px-4 py-2.5">Updated</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {projects.map((p) => (
                <tr key={p.id} className="hover:bg-slate-50">
                  <td className="px-4 py-3">
                    <Link href={`/projects/${p.id}`} className="font-medium text-slate-900 hover:text-brand-600">
                      {p.client_name}
                    </Link>
                    <div className="text-xs text-slate-500">{p.industry ?? "Industry not set"}</div>
                  </td>
                  <td className="px-4 py-3 text-slate-600">{p.persona ?? "—"}</td>
                  <td className="px-4 py-3">
                    <ProjectStatusBadge status={p.status} />
                  </td>
                  <td className="px-4 py-3 text-slate-600">{p.problem_count}</td>
                  <td className="px-4 py-3">{p.status === "confirmed" ? <OutcomeBadge outcome={p.outcome} /> : <span className="text-slate-400">—</span>}</td>
                  {user.role !== "am" && <td className="px-4 py-3 text-slate-600">{p.owner_name}</td>}
                  <td className="px-4 py-3 text-slate-500">{formatDate(p.updated_at, true)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
