"use client";

import { Fragment, useEffect, useState } from "react";
import { Meter } from "@/components/charts";
import { Card, EmptyState, ErrorNote, PageHeader, Select } from "@/components/ui";
import { api, formatPct, type PromptQuality } from "@/lib/api";

export default function PromptQualityPage() {
  const [days, setDays] = useState(180);
  const [rows, setRows] = useState<PromptQuality[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.promptQuality(days).then(setRows).catch((e) => setError(e.message));
  }, [days]);

  return (
    <div>
      <PageHeader
        title="Prompt quality"
        subtitle="Each generated output remembers the prompt versions that produced it. Compare AM ratings and call health per version before and after you edit a prompt in prompts/*.md."
        action={
          <Select aria-label="Period" className="py-1.5 text-sm" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[30, 90, 180, 365].map((d) => <option key={d} value={d}>Last {d} days</option>)}
          </Select>
        }
      />
      <ErrorNote error={error} />
      {rows === null ? (
        <p className="text-sm text-slate-400">Loading…</p>
      ) : rows.length === 0 ? (
        <EmptyState title="No data yet">Ratings and LLM calls appear here once AMs use the app.</EmptyState>
      ) : (
        <Card className="overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-2.5">Prompt</th>
                <th className="px-4 py-2.5">Version</th>
                <th className="px-4 py-2.5 text-right">Ratings</th>
                <th className="px-4 py-2.5">Useful</th>
                <th className="px-4 py-2.5 text-right">Calls</th>
                <th className="px-4 py-2.5 text-right">Errors</th>
                <th className="px-4 py-2.5 text-right">Avg latency</th>
                <th className="px-4 py-2.5 text-right">Avg output tokens</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 tabular-nums">
              {rows.map((r) => (
                <Fragment key={`${r.prompt}@${r.version}`}>
                  <tr>
                    <td className="px-4 py-2.5 font-mono text-xs text-slate-900">{r.prompt}</td>
                    <td className="px-4 py-2.5">{r.version}</td>
                    <td className="px-4 py-2.5 text-right">{r.up + r.down ? `${r.up} / ${r.down}` : "—"}</td>
                    <td className="px-4 py-2.5"><Meter value={r.satisfaction} /></td>
                    <td className="px-4 py-2.5 text-right">{r.calls}</td>
                    <td className="px-4 py-2.5 text-right">{r.calls ? formatPct(r.error_rate) : "—"}</td>
                    <td className="px-4 py-2.5 text-right">{r.avg_latency_ms != null ? `${(r.avg_latency_ms / 1000).toFixed(1)} s` : "—"}</td>
                    <td className="px-4 py-2.5 text-right">{r.avg_tokens_out ?? "—"}</td>
                  </tr>
                  {r.comments.length > 0 && (
                    <tr>
                      <td colSpan={8} className="bg-slate-50/60 px-4 pb-2.5 pt-0 text-xs text-slate-600">
                        “Not useful” comments: {r.comments.map((c, i) => <span key={i} className="mr-3">“{c}”</span>)}
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
