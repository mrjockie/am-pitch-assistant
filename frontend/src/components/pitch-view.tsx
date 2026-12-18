"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorNote, Input, ProgressBar, Select, Spinner, Textarea, cx } from "@/components/ui";
import { RateOutput } from "@/components/rate-output";
import { api, formatDate, type Draft, type DraftSlide, type DraftSummary, type Job, type ProjectDetail, type ScriptPart } from "@/lib/api";

const LANG = { id: "Bahasa Indonesia", en: "English" } as const;
type Tab = "slides" | "script" | "solution";

/** Poll a background job until it finishes. */
function useJob(onDone: () => void) {
  const [job, setJob] = useState<Job | null>(null);
  useEffect(() => {
    if (!job || job.status === "succeeded" || job.status === "failed") return;
    const t = setInterval(async () => {
      const j = await api.job(job.id).catch(() => null);
      if (!j) return;
      setJob(j);
      if (j.status === "succeeded") onDone();
    }, 1500);
    return () => clearInterval(t);
  }, [job, onDone]);
  return { job, setJob, running: !!job && (job.status === "queued" || job.status === "running") };
}

export function PitchView({ projectId }: { projectId: string }) {
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [versions, setVersions] = useState<DraftSummary[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("slides");
  const [language, setLanguage] = useState<"id" | "en">("id");

  const load = useCallback(
    (draftId?: string): Promise<void> =>
      Promise.all([api.project(projectId), api.drafts(projectId)])
        .then(async ([p, vs]) => {
          const d = vs.length ? await (draftId ? api.draft(projectId, draftId) : api.currentDraft(projectId)) : null;
          setProject(p);
          setLanguage(p.output_language);
          setVersions(vs);
          setDraft(d);
          setError(null);
        })
        .catch((e) => setError(e.message))
        .finally(() => setLoaded(true)),
    [projectId],
  );

  const reload = useCallback(() => load(), [load]);
  const { job, setJob, running } = useJob(reload);

  useEffect(() => {
    load();
  }, [load]);

  if (!loaded) return <p className="text-sm text-slate-400">Loading…</p>;
  if (!project) return <ErrorNote error={error} />;

  const editable = project.can_edit && project.status === "confirmed" && !!draft?.is_current && !running;
  const start = async (fn: () => Promise<Job>) => {
    setError(null);
    try {
      setJob(await fn());
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link href={`/projects/${projectId}`} className="text-xs text-slate-500 hover:text-brand-600">
            ← {project.client_name}: problems &amp; solutions
          </Link>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-slate-900">Pitch for {project.client_name}</h1>
          <p className="mt-1 text-sm text-slate-500">
            Meeting with <span className="font-medium text-slate-700">{project.persona ?? "persona not set"}</span> · {project.pitch_length} min
            {draft?.template_name && <> · Template: {draft.template_name}</>}
          </p>
        </div>
        {draft && (
          <div className="flex flex-wrap items-center gap-2">
            <Select
              value={draft.id}
              onChange={(e) => load(e.target.value)}
              className="w-auto py-1.5 text-xs"
              aria-label="Version"
            >
              {versions.map((v) => (
                <option key={v.id} value={v.id}>
                  v{v.version_no} · {LANG[v.language]} · {v.reason}
                </option>
              ))}
            </Select>
            <a href={api.draftDownloadUrl(projectId, draft.id, "pptx")}>
              <Button size="sm">Download deck (PPTX)</Button>
            </a>
            <a href={api.draftDownloadUrl(projectId, draft.id, "docx")}>
              <Button size="sm" variant="secondary">
                Script (DOCX)
              </Button>
            </a>
            <a href={api.draftDownloadUrl(projectId, draft.id, "pdf")}>
              <Button size="sm" variant="secondary">
                Script (PDF)
              </Button>
            </a>
          </div>
        )}
      </div>

      <ErrorNote error={error} />

      {project.status !== "confirmed" && (
        <Card className="border-amber-200 bg-amber-50/50 p-4 text-sm text-amber-900">
          The project is not confirmed (status: {project.status}). Confirm the problems and solutions before generating or changing the pitch.
        </Card>
      )}

      {running && (
        <Card className="p-5">
          <div className="flex items-center gap-3">
            <Spinner className="h-5 w-5 text-brand-600" />
            <p className="flex-1 text-sm text-slate-700">{job?.message ?? "Queued"}…</p>
          </div>
          <div className="mt-3">
            <ProgressBar value={job?.progress ?? 0.05} />
          </div>
        </Card>
      )}
      {job?.status === "failed" && <ErrorNote error={`The job failed: ${(job.error ?? "").split("\n")[0]}`} />}

      {!draft ? (
        project.status === "confirmed" &&
        !running && (
          <Card className="p-6">
            <p className="font-medium text-slate-900">Generate the pitch</p>
            <p className="mt-1 text-sm text-slate-500">
              Creates one integrated solution, a {project.pitch_length}-minute deck (main slides + appendix with official toolkit slides and sources, speaker
              notes) and a pitching script. Only the confirmed relevant problems and selected products are used; internal notes never appear.
            </p>
            <div className="mt-4 flex items-center gap-2">
              <Select value={language} onChange={(e) => setLanguage(e.target.value as "id" | "en")} className="w-48" aria-label="Language">
                <option value="id">Bahasa Indonesia</option>
                <option value="en">English</option>
              </Select>
              {project.can_edit && <Button onClick={() => start(() => api.generateDraft(projectId, language))}>Generate pitch</Button>}
            </div>
          </Card>
        )
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="blue">{LANG[draft.language]}</Badge>
            <Badge>v{draft.version_no} · {formatDate(draft.created_at, true)}</Badge>
            {!draft.is_current && <Badge tone="amber">Older version (read-only)</Badge>}
            {draft.outdated && <Badge tone="amber" title="Problems or products changed after this pitch was generated">Outdated: problems were re-confirmed</Badge>}
            <div className="ml-auto flex flex-wrap gap-2">
              {project.can_edit && project.status === "confirmed" && !draft.is_current && (
                <Button size="sm" variant="secondary" onClick={async () => {
                    const d = await api.restoreDraft(projectId, draft.id);
                    await load(d.id);
                  }}>
                  Restore this version
                </Button>
              )}
              {editable && (
                <>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => start(() => api.translateDraft(projectId, draft.id, draft.language === "id" ? "en" : "id"))}
                    title="Translates the current version using the glossary; your edits are kept"
                  >
                    Switch to {draft.language === "id" ? "English" : "Bahasa Indonesia"}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => start(() => api.generateDraft(projectId, draft.language))}>
                    Regenerate everything
                  </Button>
                </>
              )}
            </div>
          </div>

          {draft.warnings.length > 0 && (
            <Card className="border-amber-200 bg-amber-50/40 p-4">
              <p className="text-sm font-medium text-amber-900">Checks applied to this version ({draft.warnings.length})</p>
              <ul className="mt-1 list-inside list-disc text-xs text-amber-900/80">
                {draft.warnings.map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            </Card>
          )}

          <div className="flex gap-1 border-b border-slate-200" role="tablist">
            {(["slides", "script", "solution"] as Tab[]).map((t) => (
              <button
                key={t}
                role="tab"
                aria-selected={tab === t}
                onClick={() => setTab(t)}
                className={cx("border-b-2 px-4 py-2 text-sm font-medium", tab === t ? "border-brand-600 text-brand-700" : "border-transparent text-slate-500 hover:text-slate-800")}
              >
                {t === "slides" ? `Slides (${draft.slides.length})` : t === "script" ? "Pitching script" : "Integrated solution"}
              </button>
            ))}
          </div>

          {tab === "slides" && <SlidesTab draft={draft} projectId={projectId} editable={editable} onJob={setJob} onSaved={setDraftAndList(setDraft, load)} />}
          {tab === "script" && <ScriptTab draft={draft} projectId={projectId} editable={editable} onJob={setJob} />}
          {tab === "solution" && <SolutionTab draft={draft} />}
          <div className="mt-4 rounded-md border border-slate-200 bg-white px-4 py-3">
            <RateOutput
              key={`${draft.id}-${tab}`}
              projectId={projectId}
              draftId={draft.id}
              target={tab === "slides" ? "deck" : tab === "script" ? "script" : "solution"}
            />
          </div>
        </>
      )}
    </div>
  );
}

function setDraftAndList(setDraft: (d: Draft) => void, load: (id?: string) => Promise<void>) {
  return (d: Draft) => {
    setDraft(d);
    load(d.id);
  };
}

function Citations({ draft, slide }: { draft: Draft; slide: { passage_ids: string[]; source_ids?: string[] } }) {
  const [open, setOpen] = useState(false);
  const n = slide.passage_ids.length + (slide.source_ids?.length ?? 0);
  if (!n) return <p className="text-[11px] text-slate-400">No citations on this slide.</p>;
  return (
    <div>
      <button type="button" className="text-xs text-sky-700 hover:underline" onClick={() => setOpen(!open)}>
        {open ? "Hide" : "Show"} {n} source{n === 1 ? "" : "s"} (shown here only, never on the slide)
      </button>
      {open && (
        <ul className="mt-1.5 space-y-1.5 text-xs">
          {slide.passage_ids.map((pid) => {
            const p = draft.passages[pid];
            return p ? (
              <li key={pid}>
                <span className="font-medium text-slate-700">{p.label}</span>
                <p className="line-clamp-3 whitespace-pre-line text-slate-500">{p.text}</p>
              </li>
            ) : null;
          })}
          {(slide.source_ids ?? []).map((sid) => {
            const s = draft.sources[sid];
            return s ? (
              <li key={sid}>
                <span className="font-medium text-sky-700">[{sid.slice(1)}]</span>{" "}
                <a href={s.url} target="_blank" rel="noreferrer noopener" className="text-slate-700 underline decoration-slate-300">
                  {s.title ?? s.url}
                </a>{" "}
                <span className="text-slate-400">· retrieved {formatDate(s.retrieved_at)}</span>
              </li>
            ) : null;
          })}
        </ul>
      )}
    </div>
  );
}

function SlidesTab({ draft, projectId, editable, onJob, onSaved }: { draft: Draft; projectId: string; editable: boolean; onJob: (j: Job) => void; onSaved: (d: Draft) => void }) {
  const mainCount = draft.slides.filter((s) => s.section === "main").length;
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-500">
        {mainCount} main slides + {draft.slides.length - mainCount} appendix slides. Speaker notes are included in the PPTX.
      </p>
      {draft.slides.map((s, i) => (
        <SlideCard key={`${draft.id}-${i}`} slide={s} index={i} draft={draft} projectId={projectId} editable={editable && s.section === "main"} onJob={onJob} onSaved={onSaved} />
      ))}
    </div>
  );
}

function SlideCard({ slide, index, draft, projectId, editable, onJob, onSaved }: {
  slide: DraftSlide; index: number; draft: Draft; projectId: string; editable: boolean; onJob: (j: Job) => void; onSaved: (d: Draft) => void;
}) {
  const [mode, setMode] = useState<"view" | "edit" | "regen">("view");
  const [title, setTitle] = useState(slide.title);
  const [bullets, setBullets] = useState(slide.bullets.join("\n"));
  const [notes, setNotes] = useState(slide.notes);
  const [instruction, setInstruction] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showNotes, setShowNotes] = useState(false);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      setMode("view");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card className={cx("flex gap-4 p-4", slide.section === "appendix" && "bg-slate-50")} >
      <div className="w-8 shrink-0 pt-0.5 text-right text-sm font-semibold text-slate-400">{index + 1}</div>
      <div className="min-w-0 flex-1 space-y-2" data-testid="slide-card">
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge tone={slide.section === "main" ? "blue" : "gray"}>{slide.section === "main" ? slide.kind.replace("_", " ") : "appendix"}</Badge>
          {slide.problem_ids.map((q) => (
            <Badge key={q} title={draft.problems.find((p) => p.qid === q)?.statement}>
              {q}
            </Badge>
          ))}
          {editable && mode === "view" && (
            <span className="ml-auto flex gap-3 text-xs">
              <button type="button" className="text-sky-700 hover:underline" onClick={() => setMode("edit")}>
                Edit
              </button>
              <button type="button" className="text-sky-700 hover:underline" onClick={() => setMode("regen")}>
                Regenerate
              </button>
            </span>
          )}
        </div>

        {mode === "edit" ? (
          <div className="space-y-2">
            <Input value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Slide title" />
            <Textarea rows={Math.max(3, slide.bullets.length + 1)} value={bullets} onChange={(e) => setBullets(e.target.value)} aria-label="Bullets, one per line" />
            <Textarea rows={3} value={notes} onChange={(e) => setNotes(e.target.value)} aria-label="Speaker notes" />
            <div className="flex gap-2">
              <Button
                size="sm"
                loading={busy}
                onClick={() =>
                  run(async () => onSaved(await api.editSlide(projectId, draft.id, index, { title, bullets: bullets.split("\n"), notes })))
                }
              >
                Save as new version
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setMode("view")}>
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <>
            <h3 className="text-[15px] font-semibold text-slate-900">{slide.title}</h3>
            {slide.subtitle && <p className="text-sm text-slate-500">{slide.subtitle}</p>}
            {slide.kind === "appendix_official_slide" && slide.image_asset_id ? (
              // eslint-disable-next-line @next/next/no-img-element -- authenticated API image, not a static asset
              <img src={api.slideImageUrl(slide.image_asset_id)} alt={slide.title} className="max-h-64 rounded border border-slate-200" />
            ) : (
              slide.bullets.length > 0 && (
                <ul className="list-inside list-disc space-y-0.5 text-sm text-slate-700">
                  {slide.bullets.map((b, i) => (
                    <li key={i}>{b}</li>
                  ))}
                </ul>
              )
            )}
          </>
        )}

        {mode === "regen" && (
          <div className="flex flex-wrap items-center gap-2 rounded-md bg-slate-50 p-2">
            <Input value={instruction} onChange={(e) => setInstruction(e.target.value)} placeholder="What should change? e.g. shorter, more about risk KPIs" className="flex-1 py-1" aria-label="Instruction" />
            <Button size="sm" loading={busy} onClick={() => run(async () => onJob(await api.regenerateSlide(projectId, draft.id, index, instruction)))}>
              Regenerate slide
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setMode("view")}>
              Cancel
            </Button>
          </div>
        )}

        {slide.notes && mode !== "edit" && (
          <div>
            <button type="button" className="text-xs text-slate-500 hover:underline" onClick={() => setShowNotes(!showNotes)}>
              {showNotes ? "Hide" : "Show"} speaker notes
            </button>
            {showNotes && <p className="mt-1 whitespace-pre-line rounded bg-slate-50 p-2 text-sm text-slate-600">{slide.notes}</p>}
          </div>
        )}
        <Citations draft={draft} slide={slide} />
        {error && <p className="text-xs text-brand-700">{error}</p>}
      </div>
    </Card>
  );
}

function PartRegen({ part, draft, projectId, editable, onJob }: { part: ScriptPart; draft: Draft; projectId: string; editable: boolean; onJob: (j: Job) => void }) {
  const [open, setOpen] = useState(false);
  const [instruction, setInstruction] = useState("");
  if (!editable) return null;
  if (!open)
    return (
      <button type="button" className="text-xs text-sky-700 hover:underline" onClick={() => setOpen(true)}>
        Regenerate
      </button>
    );
  return (
    <span className="flex flex-1 items-center gap-2">
      <Input value={instruction} onChange={(e) => setInstruction(e.target.value)} placeholder="Instruction (optional)" className="py-1 text-xs" />
      <Button size="sm" onClick={async () => (onJob(await api.regenerateScript(projectId, draft.id, part, instruction)), setOpen(false))}>
        Go
      </Button>
    </span>
  );
}

function ScriptTab({ draft, projectId, editable, onJob }: { draft: Draft; projectId: string; editable: boolean; onJob: (j: Job) => void }) {
  const sc = draft.script;
  const total = sc.sections.reduce((n, s) => n + s.minutes, 0);
  const head = (title: string, part?: ScriptPart) => (
    <div className="flex items-center justify-between gap-3">
      <h3 className="font-semibold text-slate-900">{title}</h3>
      {part && <PartRegen part={part} draft={draft} projectId={projectId} editable={editable} onJob={onJob} />}
    </div>
  );
  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-500">
        Talk time: {total} min. The rest of the meeting is for discussion. This script is internal, for the AM only.
      </p>
      <Card className="space-y-2 p-4">
        {head("Opening", "opening")}
        <p className="whitespace-pre-line text-sm text-slate-700">{sc.opening}</p>
      </Card>
      {sc.sections.map((s) => (
        <Card key={s.slide_no} className="space-y-1 p-4">
          <div className="flex items-center justify-between">
            <h3 className="font-medium text-slate-900">
              Slide {s.slide_no}: {s.title}
            </h3>
            <Badge>{s.minutes} min</Badge>
          </div>
          <p className="whitespace-pre-line text-sm text-slate-700">{s.talk_track}</p>
          {s.transition && <p className="text-xs italic text-slate-500">→ {s.transition}</p>}
        </Card>
      ))}
      <Card className="space-y-2 p-4">
        {head("Closing", "closing")}
        <p className="whitespace-pre-line text-sm text-slate-700">{sc.closing}</p>
      </Card>
      <Card className="space-y-2 p-4">
        {head("Discovery questions", "discovery_questions")}
        <ol className="list-inside list-decimal space-y-0.5 text-sm text-slate-700">
          {sc.discovery_questions.map((q, i) => (
            <li key={i}>{q}</li>
          ))}
        </ol>
      </Card>
      <Card className="space-y-2 p-4">
        {head("Handling objections", "objections")}
        {sc.objections.map((o, i) => (
          <div key={i} className="text-sm">
            <p className="font-medium text-slate-800">“{o.objection}”</p>
            <p className="text-slate-600">{o.response}</p>
          </div>
        ))}
      </Card>
    </div>
  );
}

function SolutionTab({ draft }: { draft: Draft }) {
  const s = draft.solution;
  return (
    <div className="space-y-4">
      <Card className="p-5">
        <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">Integrated solution</p>
        <h2 className="text-xl font-semibold text-slate-900">{s.name}</h2>
        <p className="mt-1 text-slate-700">{s.headline}</p>
        <p className="mt-2 text-sm text-slate-600">{s.summary}</p>
        {s.how_it_fits_together && <p className="mt-2 text-sm text-slate-600">{s.how_it_fits_together}</p>}
      </Card>
      <Card>
        <CardHeader title="Components" />
        <div className="space-y-3 px-5 pb-5">
          {s.components.map((c) => (
            <div key={c.product_name} className="rounded-md border border-slate-200 p-3">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-medium text-slate-900">{c.product_name}</span>
                {c.problem_ids.map((q) => (
                  <Badge key={q} title={draft.problems.find((p) => p.qid === q)?.statement}>
                    {q}
                  </Badge>
                ))}
              </div>
              <p className="text-sm text-slate-600">{c.role}</p>
              <Citations draft={draft} slide={c} />
            </div>
          ))}
          {s.components.length === 0 && <EmptyState title="No components" />}
        </div>
      </Card>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Implementation" />
          <ol className="space-y-2 px-5 pb-5 text-sm">
            {s.implementation.map((st, i) => (
              <li key={i}>
                <span className="font-medium text-slate-800">
                  {i + 1}. {st.name}
                </span>
                {st.duration && <span className="text-slate-500"> · {st.duration}</span>}
                <ul className="list-inside list-disc text-slate-600">
                  {st.activities.map((a, j) => (
                    <li key={j}>{a}</li>
                  ))}
                </ul>
              </li>
            ))}
          </ol>
        </Card>
        <Card>
          <CardHeader title="Expected outcomes" />
          <ul className="space-y-2 px-5 pb-5 text-sm">
            {s.outcomes.map((o, i) => (
              <li key={i} className="text-slate-700">
                {o.is_assumption ? <Badge tone="amber">Assumption</Badge> : <Badge tone="green">From toolkit</Badge>} {o.text}
              </li>
            ))}
          </ul>
        </Card>
      </div>
      {(s.gaps.length > 0 || s.assumptions.length > 0) && (
        <Card>
          <CardHeader title="Gaps and assumptions" />
          <ul className="list-inside list-disc space-y-1 px-5 pb-5 text-sm text-slate-600">
            {s.gaps.map((g) => (
              <li key={g.problem_id}>
                <span className="font-medium">Gap {g.problem_id}:</span> {draft.problems.find((p) => p.qid === g.problem_id)?.statement} — {g.note}
              </li>
            ))}
            {s.assumptions.map((a, i) => (
              <li key={i}>{a}</li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
