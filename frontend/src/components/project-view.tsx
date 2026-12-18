"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ProblemCard, SourceRefs, decisionLabel } from "@/components/problem-card";
import { ProjectStatusBadge } from "@/components/project-status";
import { OutcomeCard } from "@/components/outcome-card";
import { RadarSearchForm } from "@/components/radar-search-form";
import { RateOutput } from "@/components/rate-output";
import { Badge, Button, Card, CardHeader, ErrorNote, Input, Modal, ProgressBar, Spinner, Textarea } from "@/components/ui";
import { api, formatDate, type ProjectDetail, type Snapshot, type Source, type Toolkit } from "@/lib/api";

export function ProjectView({ id }: { id: string }) {
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [toolkits, setToolkits] = useState<Toolkit[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [watchOpen, setWatchOpen] = useState(false);
  const router = useRouter();

  const load = useCallback(() => {
    api
      .project(id)
      .then((p) => {
        setProject(p);
        setError(null);
      })
      .catch((e) => setError(e.message));
  }, [id]);

  useEffect(() => {
    load();
    api.toolkits().then(setToolkits).catch(() => undefined);
  }, [load]);

  // Poll while background work is running (research or product mapping).
  const working = !!project && (project.status === "researching" || project.problems.some((p) => p.mapping_status === "mapping"));
  useEffect(() => {
    if (!working) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [working, load]);

  const sources = useMemo(() => new Map<string, Source>((project?.sources ?? []).map((s) => [s.id, s])), [project]);

  if (error && !project) return <ErrorNote error={error} />;
  if (!project) return <p className="text-sm text-slate-400">Loading…</p>;

  const editable = project.can_edit && project.status === "awaiting_confirmation";
  const run = async (label: string, fn: () => Promise<unknown>) => {
    setBusy(label);
    setError(null);
    try {
      await fn();
      load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const move = (index: number, dir: -1 | 1) => {
    const order = project.problems.map((p) => p.id);
    const j = index + dir;
    [order[index], order[j]] = [order[j], order[index]];
    run("reorder", () => api.reorderProblems(project.id, order));
  };

  const decided = project.problems.filter((p) => p.decision !== "pending").length;
  const relevant = project.problems.filter((p) => p.decision === "relevant");

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link href="/projects" className="text-xs text-slate-500 hover:text-brand-600">
            ← Pitch projects
          </Link>
          <div className="mt-1 flex flex-wrap items-center gap-3">
            <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{project.client_name}</h1>
            <ProjectStatusBadge status={project.status} />
          </div>
          <p className="mt-1 text-sm text-slate-500">
            {project.industry ?? "Industry not set"} · Meeting with <span className="font-medium text-slate-700">{project.persona ?? "persona not set"}</span>
            {project.meeting_date && <> · {formatDate(project.meeting_date)}</>} · {project.output_language === "id" ? "Bahasa Indonesia" : "English"} · {project.pitch_length} min
            {project.owner_name && <> · Owner: {project.owner_name}</>}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="ghost" size="sm" onClick={() => setHistoryOpen(true)}>
            Version history
          </Button>
          <Button variant="ghost" size="sm" onClick={() => setWatchOpen(true)} title="Get alerts for tenders and news about this client">
            Watch this client
          </Button>
          {project.can_edit && project.status !== "researching" && (
            <Button variant="secondary" size="sm" onClick={() => setSettingsOpen(true)}>
              Edit details
            </Button>
          )}
          {project.can_edit && ["awaiting_confirmation", "draft", "research_failed"].includes(project.status) && (
            <Button
              variant="secondary"
              size="sm"
              loading={busy === "research"}
              onClick={() => run("research", () => api.startResearch(project.id))}
              title="Keeps problems you wrote or already decided; replaces undecided AI suggestions"
            >
              {project.status === "draft" ? "Start research" : project.status === "research_failed" ? "Retry research" : "Re-run research"}
            </Button>
          )}
          {project.can_edit && project.status === "confirmed" && (
            <Button variant="secondary" size="sm" loading={busy === "reopen"} onClick={() => run("reopen", () => api.reopenProject(project.id))}>
              Reopen for changes
            </Button>
          )}
        </div>
      </div>

      <ErrorNote error={error} />

      {project.status === "researching" && (
        <Card className="p-6">
          <div className="flex items-center gap-3">
            <Spinner className="h-5 w-5 text-brand-600" />
            <div className="flex-1">
              <p className="font-medium text-slate-900">Researching {project.client_name}…</p>
              <p className="text-sm text-slate-500">{project.job?.message ?? "Queued"} — this usually takes 1–3 minutes. You can leave this page.</p>
            </div>
          </div>
          <div className="mt-4">
            <ProgressBar value={project.job?.progress ?? 0.02} />
          </div>
        </Card>
      )}

      {project.status === "research_failed" && (
        <Card className="border-brand-100 p-5">
          <p className="font-medium text-brand-700">Research did not finish</p>
          <p className="mt-1 text-sm text-slate-600">{project.research_error}</p>
          <p className="mt-2 text-xs text-slate-500">Problems you added are kept. Use “Retry research” to try again.</p>
        </Card>
      )}

      {project.status === "confirmed" && (
        <Card className="border-emerald-200 bg-emerald-50/40 p-5">
          <p className="font-medium text-emerald-800">
            Confirmed on {formatDate(project.confirmed_at, true)} — {relevant.length} relevant problem{relevant.length === 1 ? "" : "s"},{" "}
            {relevant.reduce((n, p) => n + p.mappings.filter((m) => m.selected).length, 0)} product mapping(s).
          </p>
          <p className="mt-1 text-sm text-slate-600">
            Your decisions were saved as feedback, so future research on this client and industry avoids what is already served or not relevant.
          </p>
          <div className="mt-3">
            <Link href={`/projects/${project.id}/pitch`}>
              <Button>Open pitch: solution, deck &amp; script</Button>
            </Link>
          </div>
        </Card>
      )}

      {project.research && project.status !== "researching" && <ResearchSummary project={project} sources={sources} />}

      {project.problems.length > 0 && project.status !== "researching" && (
        <section className="space-y-3">
          <div className="flex flex-wrap items-end justify-between gap-2">
            <div>
              <h2 className="text-lg font-semibold text-slate-900">Problem statements</h2>
              <p className="text-sm text-slate-500">
                {editable
                  ? "Decide on each problem, fix the wording, adjust products and put the most important first."
                  : `${decided} of ${project.problems.length} decided.`}
              </p>
            </div>
            {editable && (
              <p className="text-sm text-slate-500">
                <span className="font-medium text-slate-800">{decided}</span> / {project.problems.length} decided
              </p>
            )}
          </div>
          {project.problems.map((p, i) => (
            <ProblemCard
              key={p.id}
              p={p}
              index={i}
              total={project.problems.length}
              projectId={project.id}
              editable={editable}
              sources={sources}
              toolkits={toolkits}
              onChange={load}
              onMove={(dir) => move(i, dir)}
            />
          ))}
          {editable && <AddProblem projectId={project.id} onAdded={load} />}
        </section>
      )}

      {editable && (
        <Card className="sticky bottom-4 z-10 flex flex-wrap items-center justify-between gap-3 p-4 shadow-lg">
          <div className="text-sm">
            {project.blockers.length ? (
              <ul className="list-inside list-disc text-slate-600">
                {project.blockers.map((b) => (
                  <li key={b}>{b}</li>
                ))}
              </ul>
            ) : (
              <p className="text-emerald-700">Ready to confirm: {relevant.length} relevant problem(s).</p>
            )}
          </div>
          <Button disabled={project.blockers.length > 0} loading={busy === "confirm"} onClick={() => run("confirm", () => api.confirmProject(project.id))}>
            Confirm problems &amp; solutions
          </Button>
        </Card>
      )}

      {project.sources.length > 0 && project.status !== "researching" && (
        <Card>
          <CardHeader title="All sources" subtitle="Public web pages used in the research, with the date we retrieved them." />
          <ol className="space-y-1.5 px-5 pb-5 text-sm">
            {project.sources.map((s) => (
              <li key={s.id} className="flex gap-2">
                <span className="w-7 shrink-0 text-right font-medium text-sky-700">[{s.ordinal}]</span>
                <span className="min-w-0">
                  <a href={s.url} target="_blank" rel="noreferrer noopener" className="text-slate-800 underline decoration-slate-300 hover:text-brand-600">
                    {s.title ?? s.url}
                  </a>
                  <span className="block truncate text-xs text-slate-400">
                    {s.url} {s.page_age ? `· published ${s.page_age}` : ""} · retrieved {formatDate(s.retrieved_at, true)}
                  </span>
                </span>
              </li>
            ))}
          </ol>
        </Card>
      )}

      <HistoryModal open={historyOpen} onClose={() => setHistoryOpen(false)} project={project} onRestored={load} />
      <SettingsModal open={settingsOpen} onClose={() => setSettingsOpen(false)} project={project} onSaved={load} />
      {!editable && project.status === "confirmed" && <ConfirmedSummary project={project} />}
      {project.status === "confirmed" && <OutcomeCard project={project} onSaved={setProject} />}
      <Modal open={watchOpen} onClose={() => setWatchOpen(false)} title="Watch this client on the opportunity radar">
        <RadarSearchForm
          initial={{ mode: "client", client_name: project.client_name, industry: project.industry ?? undefined }}
          onSaved={(s) => router.push(`/radar/${s.id}`)}
        />
      </Modal>
    </div>
  );
}

function ResearchSummary({ project, sources }: { project: ProjectDetail; sources: Map<string, Source> }) {
  const r = project.research!;
  const [showDropped, setShowDropped] = useState(false);
  return (
    <Card>
      <CardHeader
        title="Client & industry research"
        subtitle={
          <>
            Researched {formatDate(r.researched_at, true)}
            {r.prior_feedback_used ? ` · used ${r.prior_feedback_used} earlier decision(s) on this client/industry` : ""}
          </>
        }
      />
      <div className="space-y-4 px-5 pb-5 text-sm">
        {r.warning && <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-amber-900">{r.warning}</div>}
        {r.client_overview?.text && (
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">Client overview</p>
            <p className="text-slate-700">
              {r.client_overview.text}
              <SourceRefs ids={r.client_overview.source_ids} sources={sources} />
            </p>
          </div>
        )}
        {!!r.industry_context?.length && (
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">Industry context</p>
            <ul className="list-inside list-disc space-y-0.5 text-slate-700">
              {r.industry_context.map((c, i) => (
                <li key={i}>
                  {c.text}
                  <SourceRefs ids={c.source_ids} sources={sources} />
                </li>
              ))}
            </ul>
          </div>
        )}
        {!!r.unknowns?.length && (
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">Not confirmed by research — ask in the meeting</p>
            <ul className="list-inside list-disc space-y-0.5 text-slate-600">
              {r.unknowns.map((u, i) => (
                <li key={i}>{u}</li>
              ))}
            </ul>
          </div>
        )}
        {!!r.dropped?.length && (
          <div>
            <button type="button" className="text-xs text-sky-700 hover:underline" onClick={() => setShowDropped(!showDropped)}>
              {showDropped ? "Hide" : "Show"} {r.dropped.length} suggestion(s) removed by the grounding checks
            </button>
            {showDropped && (
              <ul className="mt-1 space-y-0.5 text-xs text-slate-500">
                {r.dropped.map((d, i) => (
                  <li key={i}>
                    “{d.statement}” — <span className="italic">{d.reason}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
      <div className="border-t border-slate-100 px-5 py-3">
        <RateOutput projectId={project.id} target="research" />
      </div>
    </Card>
  );
}

function AddProblem({ projectId, onAdded }: { projectId: string; onAdded: () => void }) {
  const [open, setOpen] = useState(false);
  const [statement, setStatement] = useState("");
  const [evidence, setEvidence] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!open)
    return (
      <Button variant="secondary" onClick={() => setOpen(true)}>
        + Add a new problem
      </Button>
    );
  return (
    <Card className="space-y-3 p-4">
      <p className="text-sm font-medium text-slate-800">New problem (from you)</p>
      <Textarea rows={2} value={statement} onChange={(e) => setStatement(e.target.value)} placeholder="Describe the client's problem in one sentence" aria-label="New problem statement" />
      <Input value={evidence} onChange={(e) => setEvidence(e.target.value)} placeholder="How do you know? (optional, internal)" />
      <ErrorNote error={error} />
      <div className="flex gap-2">
        <Button
          size="sm"
          loading={busy}
          disabled={statement.trim().length < 3}
          onClick={async () => {
            setBusy(true);
            setError(null);
            try {
              await api.addProblem(projectId, { statement, evidence: evidence || undefined });
              setStatement("");
              setEvidence("");
              setOpen(false);
              onAdded();
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          Add &amp; find products
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </Card>
  );
}

function HistoryModal({ open, onClose, project, onRestored }: { open: boolean; onClose: () => void; project: ProjectDetail; onRestored: () => void }) {
  const [snaps, setSnaps] = useState<Snapshot[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  useEffect(() => {
    if (open) api.snapshots(project.id).then(setSnaps).catch((e) => setError(e.message));
  }, [open, project.id, project.updated_at]);
  const canRestore = project.can_edit && project.status === "awaiting_confirmation";
  return (
    <Modal open={open} onClose={onClose} title="Version history">
      <ErrorNote error={error} />
      {!snaps ? (
        <p className="text-sm text-slate-400">Loading…</p>
      ) : snaps.length === 0 ? (
        <p className="text-sm text-slate-500">No saved versions yet.</p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {snaps.map((s) => (
            <li key={s.id} className="flex items-center justify-between gap-3 py-2 text-sm">
              <div>
                <span className="font-medium">v{s.version_no}</span> · {s.reason}
                <div className="text-xs text-slate-400">{formatDate(s.created_at, true)}</div>
              </div>
              {canRestore && (
                <Button
                  size="sm"
                  variant="secondary"
                  loading={busy === s.id}
                  onClick={async () => {
                    setBusy(s.id);
                    try {
                      await api.restoreSnapshot(project.id, s.id);
                      onRestored();
                      onClose();
                    } catch (e) {
                      setError((e as Error).message);
                    } finally {
                      setBusy(null);
                    }
                  }}
                >
                  Restore
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {!canRestore && <p className="mt-3 text-xs text-slate-400">Versions can be restored while the project is under review.</p>}
    </Modal>
  );
}

function SettingsModal({ open, onClose, project, onSaved }: { open: boolean; onClose: () => void; project: ProjectDetail; onSaved: () => void }) {
  const [form, setForm] = useState({
    industry: project.industry ?? "",
    persona: project.persona ?? "",
    meeting_notes: project.meeting_notes ?? "",
    meeting_date: project.meeting_date ?? "",
    output_language: project.output_language,
    pitch_length: project.pitch_length,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof typeof form, v: string | number) => setForm({ ...form, [k]: v });
  return (
    <Modal open={open} onClose={onClose} title="Project details">
      <div className="space-y-3 text-sm">
        <label className="block">
          Industry
          <Input value={form.industry} onChange={(e) => set("industry", e.target.value)} />
        </label>
        <label className="block">
          Persona (job title)
          <Input value={form.persona} onChange={(e) => set("persona", e.target.value)} />
        </label>
        <label className="block">
          Meeting notes (internal)
          <Textarea rows={3} value={form.meeting_notes} onChange={(e) => set("meeting_notes", e.target.value)} />
        </label>
        <div className="grid grid-cols-3 gap-2">
          <label className="block">
            Meeting date
            <Input type="date" value={form.meeting_date} onChange={(e) => set("meeting_date", e.target.value)} />
          </label>
          <label className="block">
            Language
            <select className="w-full rounded-md border border-slate-300 px-2 py-2" value={form.output_language} onChange={(e) => set("output_language", e.target.value)}>
              <option value="id">Bahasa Indonesia</option>
              <option value="en">English</option>
            </select>
          </label>
          <label className="block">
            Length
            <select className="w-full rounded-md border border-slate-300 px-2 py-2" value={form.pitch_length} onChange={(e) => set("pitch_length", Number(e.target.value))}>
              {[15, 30, 45].map((n) => (
                <option key={n} value={n}>
                  {n} min
                </option>
              ))}
            </select>
          </label>
        </div>
        <p className="text-xs text-slate-500">Changing the persona or industry does not change existing problems. Re-run research to use the new details.</p>
        <ErrorNote error={error} />
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            loading={busy}
            onClick={async () => {
              setBusy(true);
              setError(null);
              try {
                await api.updateProject(project.id, { ...form, meeting_date: form.meeting_date || null, output_language: form.output_language as "id" | "en" });
                onSaved();
                onClose();
              } catch (e) {
                setError((e as Error).message);
              } finally {
                setBusy(false);
              }
            }}
          >
            Save
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function ConfirmedSummary({ project }: { project: ProjectDetail }) {
  const others = project.problems.filter((p) => p.decision !== "relevant");
  if (!others.length) return null;
  return (
    <Card>
      <CardHeader title="Excluded from the pitch" subtitle="Internal only. These will not appear on client-facing material." />
      <ul className="space-y-1 px-5 pb-5 text-sm text-slate-600">
        {others.map((p) => (
          <li key={p.id}>
            <Badge tone="gray">{decisionLabel(p)}</Badge> <span className="ml-1">{p.statement}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}
