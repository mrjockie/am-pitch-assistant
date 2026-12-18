"use client";

import { useState } from "react";
import { Badge, Button, Input, Select, Spinner, Textarea, cx } from "@/components/ui";
import { api, formatDate, type Decision, type Mapping, type Problem, type Source, type Toolkit } from "@/lib/api";

const CATEGORY = { client_specific: "Client-specific", industry_wide: "Industry-wide" } as const;
const CONFIDENCE_TONE = { high: "green", medium: "amber", low: "gray" } as const;

export function SourceRefs({ ids, sources }: { ids: string[]; sources: Map<string, Source> }) {
  const refs = ids.map((id) => sources.get(id)).filter((s): s is Source => !!s);
  if (!refs.length) return null;
  return (
    <span className="ml-1 inline-flex flex-wrap gap-0.5 align-baseline">
      {refs.map((s) => (
        <a
          key={s.id}
          href={s.url}
          target="_blank"
          rel="noreferrer noopener"
          title={`${s.title ?? s.url} — retrieved ${formatDate(s.retrieved_at)}`}
          className="rounded bg-sky-50 px-1 text-[11px] font-medium text-sky-700 hover:bg-sky-100"
        >
          [{s.ordinal}]
        </a>
      ))}
    </span>
  );
}

function SourceList({ ids, sources }: { ids: string[]; sources: Map<string, Source> }) {
  const refs = ids.map((id) => sources.get(id)).filter((s): s is Source => !!s);
  if (!refs.length) return <p className="text-xs text-slate-400">No external source (provided by the AM).</p>;
  return (
    <ul className="space-y-1">
      {refs.map((s) => (
        <li key={s.id} className="text-xs text-slate-600">
          <span className="mr-1 font-medium text-sky-700">[{s.ordinal}]</span>
          <a href={s.url} target="_blank" rel="noreferrer noopener" className="text-slate-700 underline decoration-slate-300 hover:text-brand-600">
            {s.title ?? s.url}
          </a>
          <span className="text-slate-400">
            {" "}
            · {s.publisher ?? new URL(s.url).hostname}
            {s.page_age ? ` · published ${s.page_age}` : ""} · retrieved {formatDate(s.retrieved_at)}
          </span>
        </li>
      ))}
    </ul>
  );
}

function MappingRow({ m, editable, projectId, onChange }: { m: Mapping; editable: boolean; projectId: string; onChange: () => void }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await fn();
      onChange();
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className={cx("rounded-md border px-3 py-2", m.selected ? "border-slate-200 bg-white" : "border-dashed border-slate-200 bg-slate-50 opacity-70")}>
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2 text-sm font-medium text-slate-900">
          <input
            type="checkbox"
            checked={m.selected}
            disabled={!editable || busy}
            onChange={(e) => act(() => api.updateMapping(projectId, m.id, { selected: e.target.checked }))}
            aria-label={`Include ${m.product_name}`}
          />
          {m.product_name}
        </label>
        <Badge tone={m.fit === "strong" ? "green" : "amber"}>{m.fit === "strong" ? "Strong fit" : "Partial fit"}</Badge>
        {m.origin === "am" && <Badge tone="blue">Added by AM</Badge>}
        <button type="button" onClick={() => setOpen(!open)} className="text-xs text-sky-700 hover:underline">
          {open ? "Hide" : "Show"} {m.citations.length} toolkit citation{m.citations.length === 1 ? "" : "s"}
        </button>
        {editable && (
          <button
            type="button"
            className="ml-auto text-xs text-slate-400 hover:text-brand-600"
            disabled={busy}
            onClick={() => act(() => api.deleteMapping(projectId, m.id))}
          >
            Remove
          </button>
        )}
      </div>
      {m.rationale && <p className="mt-1 text-sm text-slate-600">{m.rationale}</p>}
      {open && (
        <ul className="mt-2 space-y-2 border-t border-slate-100 pt-2">
          {m.citations.map((c) => (
            <li key={c.chunk_id} className="text-xs">
              <p className="font-medium text-slate-700">{c.label}</p>
              <p className="mt-0.5 whitespace-pre-line text-slate-500">{c.excerpt}</p>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function DecisionEditor({ p, projectId, onChange }: { p: Problem; projectId: string; onChange: () => void }) {
  const [decision, setDecision] = useState<Decision>(p.decision);
  const [servedBy, setServedBy] = useState(p.served_by ?? "telkomsel");
  const [competitor, setCompetitor] = useState(p.competitor_name ?? "");
  const [reason, setReason] = useState(p.decision_reason ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async (d: Decision, extra: { served_by?: string; competitor_name?: string; reason?: string } = {}) => {
    setBusy(true);
    setError(null);
    try {
      await api.updateProblem(projectId, p.id, { decision: d, ...extra });
      onChange();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const choose = (d: Decision) => {
    setDecision(d);
    if (d === "relevant" || d === "pending") save(d);
  };

  const options: { value: Decision; label: string; tone: string }[] = [
    { value: "relevant", label: "Relevant", tone: "bg-emerald-600 text-white border-emerald-600" },
    { value: "served", label: "Already served", tone: "bg-amber-500 text-white border-amber-500" },
    { value: "not_relevant", label: "Not relevant", tone: "bg-slate-600 text-white border-slate-600" },
  ];

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Decision">
        {options.map((o) => (
          <button
            key={o.value}
            type="button"
            disabled={busy}
            onClick={() => choose(o.value)}
            className={cx(
              "rounded-md border px-2.5 py-1 text-xs font-medium transition-colors",
              decision === o.value ? o.tone : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50",
            )}
            aria-pressed={decision === o.value}
          >
            {o.label}
          </button>
        ))}
        {p.decision !== "pending" && (
          <button type="button" className="text-xs text-slate-400 hover:text-slate-600" onClick={() => choose("pending")} disabled={busy}>
            Undo
          </button>
        )}
        {busy && <Spinner className="h-3.5 w-3.5 text-slate-400" />}
      </div>
      {decision === "served" && (
        <div className="space-y-2 rounded-md border border-amber-200 bg-amber-50/50 p-3">
          <p className="text-[11px] font-medium uppercase tracking-wide text-amber-800">Internal note — never shown on client slides</p>
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <span className="text-slate-600">Served by:</span>
            <label className="flex items-center gap-1.5">
              <input type="radio" checked={servedBy === "telkomsel"} onChange={() => setServedBy("telkomsel")} /> Telkomsel
            </label>
            <label className="flex items-center gap-1.5">
              <input type="radio" checked={servedBy === "competitor"} onChange={() => setServedBy("competitor")} /> A competitor
            </label>
            {servedBy === "competitor" && (
              <Input value={competitor} onChange={(e) => setCompetitor(e.target.value)} placeholder="Competitor name" className="w-48 py-1" aria-label="Competitor name" />
            )}
          </div>
          <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Details (optional), e.g. contract ends Q3 2027" className="py-1" />
          <Button
            size="sm"
            loading={busy}
            disabled={servedBy === "competitor" && !competitor.trim()}
            onClick={() => save("served", { served_by: servedBy, competitor_name: competitor, reason })}
          >
            Save
          </Button>
        </div>
      )}
      {decision === "not_relevant" && (
        <div className="flex flex-wrap items-center gap-2 rounded-md border border-slate-200 bg-slate-50 p-3">
          <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Reason (optional) — helps future research" className="flex-1 py-1" />
          <Button size="sm" loading={busy} onClick={() => save("not_relevant", { reason })}>
            Save
          </Button>
        </div>
      )}
      {error && <p className="text-xs text-brand-700">{error}</p>}
    </div>
  );
}

export function ProblemCard({
  p,
  index,
  total,
  projectId,
  editable,
  sources,
  toolkits,
  onChange,
  onMove,
}: {
  p: Problem;
  index: number;
  total: number;
  projectId: string;
  editable: boolean;
  sources: Map<string, Source>;
  toolkits: Toolkit[];
  onChange: () => void;
  onMove: (dir: -1 | 1) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(p.statement);
  const [addProduct, setAddProduct] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showSources, setShowSources] = useState(false);

  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      onChange();
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  };

  const mapped = new Set(p.mappings.map((m) => m.toolkit_id));
  const available = toolkits.filter((t) => t.searchable && !mapped.has(t.id));
  const dimmed = p.decision === "not_relevant" || p.decision === "served";

  return (
    <article className={cx("rounded-lg border bg-white shadow-sm", p.decision === "relevant" ? "border-emerald-200" : "border-slate-200")} data-testid="problem-card">
      <div className="flex gap-3 p-4">
        <div className="flex flex-col items-center gap-1 pt-0.5">
          <span className="flex h-6 w-6 items-center justify-center rounded-full bg-slate-100 text-xs font-semibold text-slate-600">{index + 1}</span>
          {editable && (
            <>
              <button type="button" className="text-xs text-slate-400 hover:text-slate-700 disabled:opacity-30" disabled={index === 0} onClick={() => onMove(-1)} aria-label="Move up">
                ▲
              </button>
              <button type="button" className="text-xs text-slate-400 hover:text-slate-700 disabled:opacity-30" disabled={index === total - 1} onClick={() => onMove(1)} aria-label="Move down">
                ▼
              </button>
            </>
          )}
        </div>
        <div className="min-w-0 flex-1 space-y-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge tone={p.category === "client_specific" ? "blue" : "gray"}>{CATEGORY[p.category] ?? p.category}</Badge>
            <Badge tone={CONFIDENCE_TONE[p.confidence] ?? "gray"}>Confidence: {p.confidence}</Badge>
            <Badge tone={p.origin === "am" ? "blue" : "gray"}>{p.origin === "am" ? "From AM" : "AI suggestion"}</Badge>
            {p.original_statement && <Badge tone="amber" title={`Original: ${p.original_statement}`}>Edited</Badge>}
          </div>

          {editing ? (
            <div className="space-y-2">
              <Textarea rows={2} value={text} onChange={(e) => setText(e.target.value)} aria-label="Problem statement" />
              <div className="flex gap-2">
                <Button
                  size="sm"
                  loading={busy}
                  disabled={text.trim().length < 3}
                  onClick={async () => {
                    if (await act(() => api.updateProblem(projectId, p.id, { statement: text }))) setEditing(false);
                  }}
                >
                  Save wording
                </Button>
                <Button size="sm" variant="ghost" onClick={() => (setEditing(false), setText(p.statement))}>
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <div>
              <h3 className={cx("text-[15px] font-medium leading-snug", dimmed ? "text-slate-500 line-through decoration-slate-300" : "text-slate-900")}>
                {p.statement}
                <SourceRefs ids={p.source_ids} sources={sources} />
              </h3>
              {p.original_statement && <p className="mt-1 text-xs text-slate-400">Original: {p.original_statement}</p>}
              {editable && (
                <button type="button" className="mt-1 text-xs text-sky-700 hover:underline" onClick={() => setEditing(true)}>
                  Edit wording
                </button>
              )}
            </div>
          )}

          <div className="grid gap-2 text-sm sm:grid-cols-2">
            {p.evidence && (
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">Evidence</p>
                <p className="text-slate-600">{p.evidence}</p>
              </div>
            )}
            {p.persona_relevance && (
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">Why it matters to the persona</p>
                <p className="text-slate-600">{p.persona_relevance}</p>
              </div>
            )}
          </div>

          <div>
            <button type="button" onClick={() => setShowSources(!showSources)} className="text-xs text-sky-700 hover:underline">
              {showSources ? "Hide" : "Show"} sources ({p.source_ids.length})
            </button>
            {showSources && (
              <div className="mt-1.5">
                <SourceList ids={p.source_ids} sources={sources} />
              </div>
            )}
          </div>

          <div className="space-y-2 rounded-md bg-slate-50 p-3">
            <div className="flex items-center justify-between">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Products from the knowledge base</p>
              {editable && p.mapping_status !== "mapping" && (
                <button type="button" className="text-xs text-sky-700 hover:underline" disabled={busy} onClick={() => act(() => api.remapProblem(projectId, p.id))}>
                  Find products again
                </button>
              )}
            </div>
            {p.mapping_status === "mapping" ? (
              <p className="flex items-center gap-2 text-sm text-slate-500">
                <Spinner className="h-3.5 w-3.5" /> Finding matching products…
              </p>
            ) : p.mapping_status === "failed" ? (
              <p className="text-sm text-brand-700">Product mapping failed. Try &quot;Find products again&quot;.</p>
            ) : p.mappings.length === 0 ? (
              <div className="rounded-md border border-dashed border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
                <span className="font-medium">Gap:</span> {p.gap_note ?? "No product in the knowledge base matches this problem."}
              </div>
            ) : (
              <div className="space-y-2">
                {p.mappings.map((m) => (
                  <MappingRow key={m.id} m={m} editable={editable} projectId={projectId} onChange={onChange} />
                ))}
              </div>
            )}
            {editable && available.length > 0 && p.mapping_status !== "mapping" && (
              <div className="flex items-center gap-2 pt-1">
                <Select value={addProduct} onChange={(e) => setAddProduct(e.target.value)} className="max-w-xs py-1 text-xs" aria-label="Add a product">
                  <option value="">Add a product…</option>
                  {available.map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.product_name}
                    </option>
                  ))}
                </Select>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={!addProduct}
                  loading={busy}
                  onClick={async () => {
                    if (await act(() => api.addMapping(projectId, p.id, { toolkit_id: addProduct }))) setAddProduct("");
                  }}
                >
                  Add
                </Button>
              </div>
            )}
          </div>

          {editable ? (
            <DecisionEditor key={`${p.decision}-${p.served_by}-${p.competitor_name}`} p={p} projectId={projectId} onChange={onChange} />
          ) : (
            <p className="text-sm text-slate-600">
              Decision: <span className="font-medium">{decisionLabel(p)}</span>
              {p.decision_reason && <span className="text-slate-400"> — {p.decision_reason}</span>}
            </p>
          )}
          {editable && p.origin === "am" && (
            <button type="button" className="text-xs text-slate-400 hover:text-brand-600" onClick={() => act(() => api.deleteProblem(projectId, p.id))}>
              Delete this problem
            </button>
          )}
          {error && <p className="text-xs text-brand-700">{error}</p>}
        </div>
      </div>
    </article>
  );
}

export function decisionLabel(p: Problem): string {
  switch (p.decision) {
    case "relevant":
      return "Relevant";
    case "served":
      return p.served_by === "competitor" ? `Already served by a competitor${p.competitor_name ? ` (${p.competitor_name})` : ""}` : "Already served by Telkomsel";
    case "not_relevant":
      return "Not relevant";
    default:
      return "Not decided";
  }
}
