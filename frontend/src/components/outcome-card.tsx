"use client";

import { useEffect, useState } from "react";
import { Badge, Button, Card, CardHeader, ErrorNote, Input, Label, Select, Textarea, cx } from "@/components/ui";
import { OUTCOME_LABELS, api, formatDate, formatIdr, type Outcome, type ProjectDetail } from "@/lib/api";

const CHOICES: Outcome[] = ["open", "pitched", "won", "lost", "no_decision"];

export function OutcomeBadge({ outcome }: { outcome: Outcome }) {
  const tone = outcome === "won" ? "green" : outcome === "lost" ? "red" : outcome === "pitched" ? "blue" : "gray";
  return <Badge tone={tone}>{OUTCOME_LABELS[outcome]}</Badge>;
}

/** Win/loss tagging. Internal only: none of this reaches client-facing output; later pitches learn from the reason. */
export function OutcomeCard({ project, onSaved }: { project: ProjectDetail; onSaved: (p: ProjectDetail) => void }) {
  const [reasons, setReasons] = useState<{ value: string; label: string }[]>([]);
  const [editing, setEditing] = useState(project.outcome === "open");
  const [outcome, setOutcome] = useState<Outcome>(project.outcome);
  const [reason, setReason] = useState(project.outcome_reason ?? "");
  const [value, setValue] = useState(project.deal_value_idr ? String(project.deal_value_idr / 1e6) : "");
  const [pitchedAt, setPitchedAt] = useState(project.pitched_at ?? "");
  const [competitor, setCompetitor] = useState(project.outcome_competitor ?? "");
  const [note, setNote] = useState(project.outcome_note ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.outcomeReasons().then(setReasons).catch(() => undefined);
  }, []);

  const closed = outcome === "won" || outcome === "lost" || outcome === "no_decision";
  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const p = await api.setOutcome(project.id, {
        outcome,
        reason: closed && reason ? reason : null,
        deal_value_idr: value ? Math.round(Number(value) * 1e6) : null,
        pitched_at: outcome !== "open" && pitchedAt ? pitchedAt : null,
        competitor: outcome === "won" || outcome === "lost" ? competitor : null,
        note,
      });
      onSaved(p);
      setEditing(false);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const label = reasons.find((r) => r.value === project.outcome_reason)?.label ?? project.outcome_reason;
  return (
    <Card>
      <CardHeader
        title="Deal outcome"
        subtitle="Internal. Record what happened after the meeting; later pitches in this industry learn from the reason."
        action={!editing && project.can_edit && <Button size="sm" variant="secondary" onClick={() => setEditing(true)}>Update</Button>}
      />
      {!editing ? (
        <div className="flex flex-wrap items-center gap-x-6 gap-y-2 px-5 py-4 text-sm text-slate-600">
          <OutcomeBadge outcome={project.outcome} />
          {label && <span>Reason: <b className="text-slate-800">{label}</b></span>}
          {project.deal_value_idr != null && <span>Value: <b className="text-slate-800">{formatIdr(project.deal_value_idr)}</b></span>}
          {project.pitched_at && <span>Pitched {formatDate(project.pitched_at)}</span>}
          {project.outcome_competitor && <span>Competitor: {project.outcome_competitor}</span>}
          {project.outcome_products && project.outcome_products.length > 0 && <span>Products: {project.outcome_products.join(", ")}</span>}
          {project.outcome_note && <p className="w-full text-slate-500">{project.outcome_note}</p>}
        </div>
      ) : (
        <form onSubmit={save} className="space-y-4 px-5 py-4">
          <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Outcome">
            {CHOICES.map((o) => (
              <button
                key={o}
                type="button"
                role="radio"
                aria-checked={outcome === o}
                onClick={() => setOutcome(o)}
                className={cx("rounded-full border px-3 py-1 text-sm", outcome === o ? "border-brand-500 bg-brand-50 font-medium text-brand-700" : "border-slate-300 text-slate-600 hover:bg-slate-50")}
              >
                {OUTCOME_LABELS[o]}
              </button>
            ))}
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            {closed && (
              <div>
                <Label hint={outcome === "lost" ? "required" : "optional"}>{outcome === "won" ? "Main reason we won" : "Main reason"}</Label>
                <Select className="w-full" value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Reason">
                  <option value="">Choose…</option>
                  {reasons.map((r) => (
                    <option key={r.value} value={r.value}>{r.label}</option>
                  ))}
                </Select>
              </div>
            )}
            <div>
              <Label hint="IDR million">Deal value</Label>
              <Input type="number" min={0} step="any" value={value} onChange={(e) => setValue(e.target.value)} placeholder="e.g. 3500" aria-label="Deal value in IDR million" />
            </div>
            {outcome !== "open" && (
              <div>
                <Label>Pitch date</Label>
                <Input type="date" value={pitchedAt} onChange={(e) => setPitchedAt(e.target.value)} />
              </div>
            )}
            {(outcome === "won" || outcome === "lost") && (
              <div>
                <Label hint="optional, internal">{outcome === "lost" ? "Lost to" : "Competitor in the deal"}</Label>
                <Input value={competitor} onChange={(e) => setCompetitor(e.target.value)} />
              </div>
            )}
          </div>
          <div>
            <Label hint="optional, internal">Notes</Label>
            <Textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
          </div>
          <ErrorNote error={error} />
          <div className="flex justify-end gap-2">
            {project.outcome !== "open" && <Button type="button" variant="ghost" onClick={() => setEditing(false)}>Cancel</Button>}
            <Button type="submit" loading={busy}>Save outcome</Button>
          </div>
        </form>
      )}
    </Card>
  );
}
