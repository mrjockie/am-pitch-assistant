"use client";

import { useState } from "react";
import { Button, ErrorNote, Input, Label, Select, cx } from "@/components/ui";
import { SIGNAL_TYPES, api, type RadarSearch, type RadarSearchInput, type SignalType } from "@/lib/api";

const EMPTY: RadarSearchInput = { mode: "client", signal_types: [], schedule: "weekly", alert_min_score: 60, run_now: true };

/** Create a saved radar search. `initial` pre-fills it (e.g. "Watch this client" from a project). */
export function RadarSearchForm({ initial, onSaved }: { initial?: Partial<RadarSearchInput>; onSaved: (s: RadarSearch) => void }) {
  const [form, setForm] = useState<RadarSearchInput>({ ...EMPTY, ...initial });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (patch: Partial<RadarSearchInput>) => setForm((f) => ({ ...f, ...patch }));
  const toggleType = (t: SignalType) =>
    set({ signal_types: form.signal_types.includes(t) ? form.signal_types.filter((x) => x !== t) : [...form.signal_types, t] });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onSaved(await api.createRadarSearch(form));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="inline-flex rounded-md border border-slate-300 p-0.5 text-sm" role="tablist">
        {(["client", "discovery"] as const).map((m) => (
          <button
            key={m}
            type="button"
            role="tab"
            aria-selected={form.mode === m}
            onClick={() => set({ mode: m })}
            className={cx("rounded px-3 py-1.5", form.mode === m ? "bg-brand-600 text-white" : "text-slate-600 hover:bg-slate-100")}
          >
            {m === "client" ? "Watch a client" : "Discover new clients"}
          </button>
        ))}
      </div>
      {form.mode === "client" ? (
        <div>
          <Label>Client name</Label>
          <Input value={form.client_name ?? ""} onChange={(e) => set({ client_name: e.target.value })} placeholder="e.g. PT Maju Bersama Finance" required />
        </div>
      ) : (
        <div>
          <Label hint="what need are you looking for?">Keywords</Label>
          <Input value={form.keywords ?? ""} onChange={(e) => set({ keywords: e.target.value })} placeholder="e.g. fraud identity verification, SMS OTP, credit scoring" />
        </div>
      )}
      <div>
        <Label hint={form.mode === "discovery" ? "keywords or industry is required" : "optional"}>Industry</Label>
        <Input value={form.industry ?? ""} onChange={(e) => set({ industry: e.target.value })} placeholder="e.g. Banking, Multifinance, Retail" />
      </div>
      <div>
        <Label hint="none selected = all types">Signal types</Label>
        <div className="flex flex-wrap gap-2">
          {SIGNAL_TYPES.map((t) => (
            <label key={t.value} className={cx("flex cursor-pointer items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs",
              form.signal_types.includes(t.value) ? "border-brand-500 bg-brand-50 text-brand-700" : "border-slate-300 text-slate-600")}>
              <input type="checkbox" className="sr-only" checked={form.signal_types.includes(t.value)} onChange={() => toggleType(t.value)} />
              {t.label}
            </label>
          ))}
        </div>
      </div>
      <div className="grid grid-cols-2 gap-4">
        <div>
          <Label>Check automatically</Label>
          <Select className="w-full" value={form.schedule} onChange={(e) => set({ schedule: e.target.value as RadarSearchInput["schedule"] })}>
            <option value="daily">Daily</option>
            <option value="weekly">Weekly</option>
            <option value="off">Off (run manually)</option>
          </Select>
        </div>
        <div>
          <Label hint="0–100">Alert me from score</Label>
          <Input type="number" min={0} max={100} value={form.alert_min_score} onChange={(e) => set({ alert_min_score: Number(e.target.value) })} />
        </div>
      </div>
      <div>
        <Label hint="optional">Name</Label>
        <Input value={form.name ?? ""} onChange={(e) => set({ name: e.target.value })} placeholder="Generated from the client or keywords" />
      </div>
      <ErrorNote error={error} />
      <div className="flex justify-end">
        <Button type="submit" loading={busy}>
          Save and run now
        </Button>
      </div>
    </form>
  );
}
