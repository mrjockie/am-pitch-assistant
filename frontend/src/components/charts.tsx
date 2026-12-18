"use client";

import { cx } from "@/components/ui";

/**
 * Minimal single-series charts (one hue, thin bars, value labels, hover tooltips). Every chart on the dashboard
 * also has its numbers in a table or label, so identity never relies on colour.
 */
const BAR = "bg-sky-600";

export function HBarList({ rows, format = (v) => String(v), empty = "No data yet" }: {
  rows: { label: string; value: number; hint?: string }[];
  format?: (v: number) => string;
  empty?: string;
}) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  if (!rows.length) return <p className="text-sm text-slate-400">{empty}</p>;
  return (
    <ul className="space-y-2.5">
      {rows.map((r) => (
        <li key={r.label} className="group" title={`${r.label}: ${format(r.value)}${r.hint ? ` (${r.hint})` : ""}`}>
          <div className="flex items-baseline justify-between gap-3 text-xs">
            <span className="truncate text-slate-700">{r.label}</span>
            <span className="shrink-0 font-medium tabular-nums text-slate-900">
              {format(r.value)}
              {r.hint && <span className="ml-1 font-normal text-slate-500">{r.hint}</span>}
            </span>
          </div>
          <div className="mt-1 h-2 w-full rounded-full bg-slate-100">
            <div className={cx("h-2 rounded-full transition-opacity group-hover:opacity-80", BAR)} style={{ width: `${(r.value / max) * 100}%`, minWidth: r.value ? 4 : 0 }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

export function Columns({ rows, label }: { rows: { key: string; label: string; value: number; tip: string }[]; label: string }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <div role="img" aria-label={label}>
      <div className="flex h-28 items-end gap-2 border-b border-slate-200">
        {rows.map((r) => (
          <div key={r.key} className="group flex h-full flex-1 flex-col items-center justify-end" title={r.tip}>
            <span className="mb-1 text-[10px] tabular-nums text-slate-500 opacity-0 group-hover:opacity-100">{r.value}</span>
            <div className={cx("w-full max-w-6 rounded-t", BAR, "group-hover:opacity-80")} style={{ height: `${(r.value / max) * 100}%`, minHeight: r.value ? 4 : 0 }} />
          </div>
        ))}
      </div>
      <div className="mt-1 flex gap-2">
        {rows.map((r, i) => (
          <span key={r.key} className="flex-1 text-center text-[10px] text-slate-500">{i % 2 === 0 || rows.length <= 6 ? r.label : ""}</span>
        ))}
      </div>
    </div>
  );
}

export function Meter({ value }: { value: number | null }) {
  if (value == null) return <span className="text-slate-400">—</span>;
  return (
    <span className="inline-flex items-center gap-2" title={`Win rate ${Math.round(value * 100)}%`}>
      <span className="h-1.5 w-14 rounded-full bg-slate-100">
        <span className={cx("block h-1.5 rounded-full", BAR)} style={{ width: `${value * 100}%` }} />
      </span>
      <span className="tabular-nums">{Math.round(value * 100)}%</span>
    </span>
  );
}
