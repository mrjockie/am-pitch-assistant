"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, EmptyState, ErrorNote, Input, Label, Modal, ProgressBar, Select, Spinner, cx } from "@/components/ui";
import { SIGNAL_TYPES, api, formatDate, type RadarSearch, type RadarSignal, type SignalProduct } from "@/lib/api";

const TABS = [
  { value: "", label: "Active" },
  { value: "new", label: "New" },
  { value: "saved", label: "Saved" },
  { value: "converted", label: "Pitch projects" },
  { value: "dismissed", label: "Dismissed" },
];

const typeLabel = (t: string) => SIGNAL_TYPES.find((x) => x.value === t)?.label ?? t;

function ScoreBadge({ score, closed }: { score: number; closed: boolean }) {
  const tone = closed ? "bg-slate-100 text-slate-500" : score >= 75 ? "bg-emerald-600 text-white" : score >= 55 ? "bg-amber-400 text-slate-900" : "bg-slate-200 text-slate-700";
  return (
    <div className={cx("flex h-12 w-12 shrink-0 flex-col items-center justify-center rounded-lg", tone)} title="Relevance score (0–100)">
      <span className="text-lg font-semibold leading-none">{score}</span>
      <span className="text-[9px] uppercase tracking-wide opacity-80">score</span>
    </div>
  );
}

function ProductFit({ p }: { p: SignalProduct }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="rounded-md border border-slate-200 px-3 py-2">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium text-slate-900">{p.product_name}</span>
        <Badge tone={p.fit === "strong" ? "green" : "amber"}>{p.fit === "strong" ? "Strong fit" : "Partial fit"}</Badge>
        <button type="button" onClick={() => setOpen(!open)} className="text-xs text-sky-700 hover:underline">
          {open ? "Hide" : "Show"} {p.citations.length} toolkit citation{p.citations.length === 1 ? "" : "s"}
        </button>
      </div>
      {p.rationale && <p className="mt-1 text-sm text-slate-600">{p.rationale}</p>}
      {open && (
        <ul className="mt-2 space-y-2 border-t border-slate-100 pt-2">
          {p.citations.map((c) => (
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

function SignalCard({ s, canEdit, onChange, onConvert }: { s: RadarSignal; canEdit: boolean; onChange: () => void; onConvert: (s: RadarSignal) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const closed = s.score_breakdown.closed;
  const setStatus = async (status: "new" | "saved" | "dismissed") => {
    setBusy(true);
    setError(null);
    try {
      await api.updateSignal(s.id, status);
      onChange();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const b = s.score_breakdown;
  return (
    <Card className={cx("p-4", s.status === "dismissed" && "opacity-70")}>
      <div className="flex gap-4">
        <ScoreBadge score={s.score} closed={closed} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Badge tone={s.signal_type === "tender" ? "red" : "gray"}>{typeLabel(s.signal_type)}</Badge>
            {s.status === "new" && <Badge tone="blue">New</Badge>}
            {s.status === "saved" && <Badge tone="green">Saved</Badge>}
            {s.status === "converted" && <Badge tone="green">Pitch project</Badge>}
            {closed && <Badge tone="gray">Closed</Badge>}
            <span className="font-medium text-slate-700">{s.organization ?? "Organisation not named"}</span>
          </div>
          <h3 className="mt-1 font-semibold text-slate-900">{s.title}</h3>
          {s.summary && <p className="mt-1 text-sm text-slate-600">{s.summary}</p>}
          <dl className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-500">
            <div><dt className="inline">Published: </dt><dd className="inline text-slate-700">{formatDate(s.published_date)}</dd></div>
            {s.deadline && (
              <div><dt className="inline">Deadline: </dt><dd className={cx("inline font-medium", closed ? "text-slate-500 line-through" : "text-brand-700")}>{formatDate(s.deadline)}</dd></div>
            )}
            {s.value_text && <div><dt className="inline">Value: </dt><dd className="inline text-slate-700">{s.value_text}</dd></div>}
          </dl>
          <p className="mt-1 text-xs text-slate-500">
            Source:{" "}
            <a href={s.url} target="_blank" rel="noopener noreferrer" className="text-sky-700 hover:underline">
              {s.source_title || s.url}
            </a>
            {s.publisher && <> · {s.publisher}</>} · retrieved {formatDate(s.retrieved_at)} · via {s.connector === "web_search" ? "web search" : s.connector}
          </p>

          <div className="mt-3 space-y-2">
            {s.products.length ? (
              s.products.map((p) => <ProductFit key={p.toolkit_id} p={p} />)
            ) : (
              <p className="text-xs text-slate-500">No product in the knowledge base matches this signal.</p>
            )}
          </div>

          <details className="mt-2 text-xs text-slate-500">
            <summary className="cursor-pointer select-none hover:text-slate-700">Why this score?</summary>
            <ul className="mt-1 grid gap-1 sm:grid-cols-2">
              <li>Product fit: <b>{b.fit.points}/{b.fit.max}</b> — {b.fit.note}</li>
              <li>Signal type: <b>{b.type.points}/{b.type.max}</b> — {typeLabel(b.type.note)}</li>
              <li>Recency: <b>{b.recency.points}/{b.recency.max}</b> — {b.recency.note}</li>
              <li>Deadline: <b>{b.deadline.points}/{b.deadline.max}</b> — {b.deadline.note}</li>
            </ul>
          </details>
          <ErrorNote error={error} />
        </div>
        <div className="flex shrink-0 flex-col items-end gap-2">
          {s.status === "converted" && s.project_id ? (
            <Link href={`/projects/${s.project_id}`}>
              <Button size="sm" variant="secondary">Open pitch project</Button>
            </Link>
          ) : (
            canEdit && (
              <>
                <Button size="sm" onClick={() => onConvert(s)}>Create pitch project</Button>
                {s.status === "saved" ? (
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => setStatus("new")}>Unsave</Button>
                ) : s.status !== "dismissed" ? (
                  <Button size="sm" variant="secondary" disabled={busy} onClick={() => setStatus("saved")}>Save</Button>
                ) : null}
                {s.status === "dismissed" ? (
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => setStatus("new")}>Restore</Button>
                ) : (
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => setStatus("dismissed")}>Dismiss</Button>
                )}
              </>
            )
          )}
        </div>
      </div>
    </Card>
  );
}

function ConvertModal({ signal, onClose }: { signal: RadarSignal | null; onClose: () => void }) {
  const router = useRouter();
  const [client, setClient] = useState(signal?.organization ?? "");
  const [persona, setPersona] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!signal) return null;
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const p = await api.convertSignal(signal.id, { client_name: client, persona });
      router.push(`/projects/${p.id}`);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  };
  return (
    <Modal open onClose={onClose} title="Create a pitch project from this signal">
      <form onSubmit={submit} className="space-y-4">
        <p className="text-sm text-slate-600">
          The signal and its source link are added to the meeting notes, and client research starts right away. You can change the details later.
        </p>
        <div>
          <Label>Client name</Label>
          <Input value={client} onChange={(e) => setClient(e.target.value)} required minLength={2} />
        </div>
        <div>
          <Label hint="optional, who will you meet?">Persona</Label>
          <Input value={persona} onChange={(e) => setPersona(e.target.value)} placeholder="e.g. Chief Risk Officer" />
        </div>
        <ErrorNote error={error} />
        <div className="flex justify-end">
          <Button type="submit" loading={busy}>Create and start research</Button>
        </div>
      </form>
    </Modal>
  );
}

export function RadarView({ id }: { id: string }) {
  const router = useRouter();
  const [search, setSearch] = useState<RadarSearch | null>(null);
  const [signals, setSignals] = useState<RadarSignal[] | null>(null);
  const [tab, setTab] = useState("");
  const [minScore, setMinScore] = useState(0);
  const [converting, setConverting] = useState<RadarSignal | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(() => {
    Promise.all([api.radarSearch(id), api.radarSignals(id, tab, minScore)])
      .then(([s, sig]) => {
        setSearch(s);
        setSignals(sig);
        setError(null);
      })
      .catch((e) => setError(e.message));
  }, [id, tab, minScore]);

  useEffect(() => {
    load();
  }, [load]);

  const running = !!search?.job && ["queued", "running"].includes(search.job.status);
  useEffect(() => {
    if (!running) return;
    const t = setInterval(load, 1500);
    return () => clearInterval(t);
  }, [running, load]);

  if (error && !search) return <ErrorNote error={error} />;
  if (!search) return <p className="text-sm text-slate-400">Loading…</p>;

  const act = async (label: string, fn: () => Promise<unknown>) => {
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
  const summary = search.last_run_summary;
  const target = search.mode === "client" ? search.client_name : [search.keywords, search.industry].filter(Boolean).join(" · ");

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link href="/radar" className="text-xs text-slate-500 hover:text-brand-600">← Opportunity radar</Link>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">{search.name}</h1>
          <p className="mt-1 text-sm text-slate-500">
            {search.mode === "client" ? "Client watch" : "Discovery"}: <span className="font-medium text-slate-700">{target}</span>
            {" · "}
            {search.signal_types.length ? search.signal_types.map(typeLabel).join(", ") : "All signal types"}
            {search.owner_name && <> · Owner: {search.owner_name}</>}
          </p>
        </div>
        {search.can_edit && (
          <div className="flex flex-wrap items-center gap-2">
            <Select
              aria-label="Schedule"
              className="py-1.5 text-xs"
              value={search.schedule}
              onChange={(e) => act("schedule", () => api.updateRadarSearch(search.id, { schedule: e.target.value as RadarSearch["schedule"] }))}
            >
              <option value="daily">Check daily</option>
              <option value="weekly">Check weekly</option>
              <option value="off">Manual only</option>
            </Select>
            <Select
              aria-label="Alert threshold"
              className="py-1.5 text-xs"
              value={search.alert_min_score}
              onChange={(e) => act("alert", () => api.updateRadarSearch(search.id, { alert_min_score: Number(e.target.value) }))}
            >
              {[40, 50, 60, 70, 80, 90].concat([search.alert_min_score]).filter((v, i, a) => a.indexOf(v) === i).sort((a, b) => a - b).map((v) => (
                <option key={v} value={v}>Alert from score {v}</option>
              ))}
            </Select>
            <Button size="sm" loading={running || busy === "run"} disabled={running} onClick={() => act("run", () => api.runRadarSearch(search.id))}>
              {running ? "Running…" : "Run now"}
            </Button>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                if (confirm("Delete this search and its signals? Pitch projects created from it are kept.")) {
                  act("delete", () => api.deleteRadarSearch(search.id).then(() => router.push("/radar")));
                }
              }}
            >
              Delete
            </Button>
          </div>
        )}
      </div>

      <ErrorNote error={error} />

      {running ? (
        <Card className="p-5">
          <div className="flex items-center gap-3">
            <Spinner className="h-5 w-5 text-brand-600" />
            <p className="flex-1 text-sm text-slate-700">{search.job?.message ?? "Queued"} — searching public sources and scoring signals. You can leave this page.</p>
          </div>
          <div className="mt-3"><ProgressBar value={search.job?.progress ?? 0.02} /></div>
        </Card>
      ) : (
        summary && (
          <Card className={cx("px-5 py-3 text-sm", summary.error && "border-brand-100")}>
            <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-slate-600">
              <span>Last run {formatDate(search.last_run_at, true)}</span>
              <span><b>{summary.new}</b> new</span>
              <span><b>{summary.duplicates}</b> already known</span>
              <span><b>{summary.alerts}</b> alert{summary.alerts === 1 ? "" : "s"}</span>
              {search.next_run_at && search.schedule !== "off" && <span>Next check {formatDate(search.next_run_at, true)}</span>}
            </div>
            {summary.error && <p className="mt-1 text-brand-700">{summary.error}</p>}
            {Object.entries(summary.connectors).filter(([, c]) => c.error).map(([name, c]) => (
              <p key={name} className="mt-1 text-xs text-brand-700">{name}: {c.error}</p>
            ))}
            {summary.warnings.length > 0 && (
              <details className="mt-1 text-xs text-slate-500">
                <summary className="cursor-pointer select-none">{summary.warnings.length} item{summary.warnings.length === 1 ? "" : "s"} removed or corrected by the source check</summary>
                <ul className="mt-1 list-disc pl-5">{summary.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
              </details>
            )}
          </Card>
        )
      )}

      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200">
        <div className="flex gap-1" role="tablist">
          {TABS.map((t) => (
            <button
              key={t.value}
              role="tab"
              aria-selected={tab === t.value}
              onClick={() => setTab(t.value)}
              className={cx("-mb-px border-b-2 px-3 py-2 text-sm", tab === t.value ? "border-brand-600 font-medium text-brand-700" : "border-transparent text-slate-500 hover:text-slate-700")}
            >
              {t.label}
            </button>
          ))}
        </div>
        <Select aria-label="Minimum score" className="mb-1 py-1 text-xs" value={minScore} onChange={(e) => setMinScore(Number(e.target.value))}>
          <option value={0}>Any score</option>
          <option value={50}>Score 50+</option>
          <option value={70}>Score 70+</option>
        </Select>
      </div>

      {signals === null ? (
        <p className="text-sm text-slate-400">Loading…</p>
      ) : signals.length === 0 ? (
        <EmptyState title={running ? "Searching…" : "No signals here"}>
          {tab === "" ? "Run the search, or widen the keywords or signal types." : "Nothing in this tab yet."}
        </EmptyState>
      ) : (
        <div className="space-y-3">
          {signals.map((s) => (
            <SignalCard key={s.id} s={s} canEdit={search.can_edit} onChange={load} onConvert={setConverting} />
          ))}
        </div>
      )}
      <p className="text-xs text-slate-400">
        Signals come only from public sources and are checked in code: a signal without a real source link is dropped, and a deadline or value that is not in the source text is removed. Verify before you contact the client.
      </p>
      {converting && <ConvertModal key={converting.id} signal={converting} onClose={() => setConverting(null)} />}
    </div>
  );
}
