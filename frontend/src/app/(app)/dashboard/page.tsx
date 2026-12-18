"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth";
import { Columns, HBarList, Meter } from "@/components/charts";
import { Card, CardHeader, ErrorNote, PageHeader, Select } from "@/components/ui";
import { SIGNAL_TYPES, api, formatDate, formatIdr, formatPct, type Overview } from "@/lib/api";

const PERIODS = [30, 90, 180, 365];
const TARGETS: Record<string, string> = { research: "Research", solution: "Solution", deck: "Deck", script: "Script" };

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <Card className="px-5 py-4">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-slate-500">{sub}</p>}
    </Card>
  );
}

export default function DashboardPage() {
  const { user } = useAuth();
  const [days, setDays] = useState(90);
  const [owner, setOwner] = useState("");
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.overview(days, owner).then(setData).catch((e) => setError(e.message));
  }, [days, owner]);

  const manager = user.role !== "am";
  const o = data?.outcomes;
  return (
    <div className="space-y-6">
      <PageHeader
        title={manager ? "Team dashboard" : "My results"}
        subtitle={manager
          ? "Pipeline, win/loss and usage across Account Managers. Deal outcomes, competitor notes and values are internal."
          : "Your pipeline, win/loss and activity. Record outcomes on confirmed projects to see them here."}
        action={
          <div className="flex flex-wrap items-center gap-2">
            {manager && data?.owners && (
              <Select aria-label="Account Manager" className="py-1.5 text-sm" value={owner} onChange={(e) => setOwner(e.target.value)}>
                <option value="">All Account Managers</option>
                {data.owners.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
              </Select>
            )}
            <Select aria-label="Period" className="py-1.5 text-sm" value={days} onChange={(e) => setDays(Number(e.target.value))}>
              {PERIODS.map((d) => <option key={d} value={d}>Last {d} days</option>)}
            </Select>
            <a href={api.projectsCsvUrl(days, owner)} className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50">
              Export CSV
            </a>
          </div>
        }
      />
      <ErrorNote error={error} />
      {!data || !o ? (
        <p className="text-sm text-slate-400">Loading…</p>
      ) : (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Win rate" value={formatPct(o.win_rate)} sub={`${o.won} won · ${o.lost} lost · ${o.no_decision} no decision`} />
            <Stat label="Won value" value={formatIdr(o.won_value_idr)} sub={`Lost: ${formatIdr(o.lost_value_idr)}`} />
            <Stat label="Open pipeline" value={formatIdr(o.open_value_idr)} sub={`${o.open} open or pitched project(s)`} />
            <Stat label="Radar → projects" value={`${data.radar.converted}`} sub={`of ${data.radar.signals} signals (${formatPct(data.radar.conversion_rate)}) · ${data.radar.won_from_radar} won`} />
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Card>
              <CardHeader title="Pipeline funnel" subtitle={`Projects created in the last ${data.days} days. Each stage is counted on its own: a deal pitched with a deck made outside the app still counts as pitched.`} />
              <div className="px-5 py-4">
                <HBarList
                  rows={data.funnel.map((f, i) => ({
                    label: f.stage, value: f.count,
                    hint: i > 0 && data.funnel[0].count ? formatPct(f.count / data.funnel[0].count) : undefined,
                  }))}
                />
              </div>
            </Card>
            <Card>
              <CardHeader title="Why deals were lost" subtitle="The next pitches in the same industry are adjusted for these reasons" />
              <div className="space-y-5 px-5 py-4">
                <HBarList rows={data.loss_reasons.map((r) => ({ label: r.label, value: r.count }))} empty="No lost deals recorded" />
                {data.win_reasons.length > 0 && (
                  <p className="text-xs text-slate-500">Won mostly on: {data.win_reasons.map((r) => `${r.label.toLowerCase()} (${r.count})`).join(", ")}</p>
                )}
              </div>
            </Card>
          </div>

          {manager && !owner && (
            <Card className="overflow-hidden">
              <CardHeader title="Account Managers" />
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-2.5">AM</th>
                    <th className="px-4 py-2.5 text-right">Projects</th>
                    <th className="px-4 py-2.5 text-right">Confirmed</th>
                    <th className="px-4 py-2.5 text-right">Decks</th>
                    <th className="px-4 py-2.5 text-right">Won / lost</th>
                    <th className="px-4 py-2.5">Win rate</th>
                    <th className="px-4 py-2.5 text-right">Won value</th>
                    <th className="px-4 py-2.5 text-right">From radar</th>
                    <th className="px-4 py-2.5">Last activity</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 tabular-nums">
                  {data.per_am.map((r) => (
                    <tr key={r.user_id} className="hover:bg-slate-50">
                      <td className="px-4 py-2.5">
                        <button className="font-medium text-slate-900 hover:text-brand-600" onClick={() => setOwner(r.user_id)}>{r.name}</button>
                      </td>
                      <td className="px-4 py-2.5 text-right">{r.projects}</td>
                      <td className="px-4 py-2.5 text-right">{r.confirmed}</td>
                      <td className="px-4 py-2.5 text-right">{r.pitches}</td>
                      <td className="px-4 py-2.5 text-right">{r.won} / {r.lost}</td>
                      <td className="px-4 py-2.5"><Meter value={r.win_rate} /></td>
                      <td className="px-4 py-2.5 text-right">{formatIdr(r.won_value_idr)}</td>
                      <td className="px-4 py-2.5 text-right">{r.signals_converted}</td>
                      <td className="px-4 py-2.5 text-slate-500">{formatDate(r.last_activity)}</td>
                    </tr>
                  ))}
                  {data.per_am.length === 0 && <tr><td colSpan={9} className="px-4 py-4 text-slate-400">No projects in this period</td></tr>}
                </tbody>
              </table>
            </Card>
          )}

          <div className="grid gap-4 lg:grid-cols-5">
            <Card className="overflow-hidden lg:col-span-3">
              <CardHeader title="Products" subtitle="Proposed = in confirmed pitches; win rate uses the products in the pitch when the outcome was recorded" />
              <table className="w-full text-sm">
                <thead className="bg-slate-50 text-left text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="px-4 py-2.5">Product</th>
                    <th className="px-4 py-2.5 text-right">Proposed</th>
                    <th className="px-4 py-2.5 text-right">Won / lost</th>
                    <th className="px-4 py-2.5">Win rate</th>
                    <th className="px-4 py-2.5 text-right">Won value</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 tabular-nums">
                  {data.per_product.map((r) => (
                    <tr key={r.product}>
                      <td className="px-4 py-2.5 font-medium text-slate-900">{r.product}</td>
                      <td className="px-4 py-2.5 text-right">{r.proposed}</td>
                      <td className="px-4 py-2.5 text-right">{r.won} / {r.lost}</td>
                      <td className="px-4 py-2.5"><Meter value={r.win_rate} /></td>
                      <td className="px-4 py-2.5 text-right">{formatIdr(r.won_value_idr)}</td>
                    </tr>
                  ))}
                  {data.per_product.length === 0 && <tr><td colSpan={5} className="px-4 py-4 text-slate-400">No confirmed pitches yet</td></tr>}
                </tbody>
              </table>
            </Card>
            <Card className="lg:col-span-2">
              <CardHeader title="Product gaps" subtitle={`${data.gaps.count} relevant client problem(s) with no product — input for the product team`} />
              <ul className="divide-y divide-slate-100 text-sm">
                {data.gaps.items.map((g, i) => (
                  <li key={i} className="px-5 py-2.5">
                    <p className="text-slate-800">{g.statement}</p>
                    <p className="text-xs text-slate-500">
                      <Link href={`/projects/${g.project_id}`} className="hover:text-brand-600">{g.client}</Link>
                      {g.industry && <> · {g.industry}</>}
                    </p>
                  </li>
                ))}
                {data.gaps.count === 0 && <li className="px-5 py-3 text-slate-400">No gaps in confirmed projects</li>}
              </ul>
            </Card>
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <Card>
              <CardHeader title="Weekly activity" subtitle="Actions in the app, last 8 weeks" />
              <div className="px-5 py-4">
                <Columns
                  label="Actions per week"
                  rows={data.usage.weeks.map((w) => ({
                    key: w.week, value: w.actions,
                    label: new Date(w.week).toLocaleDateString("en-GB", { day: "2-digit", month: "short" }),
                    tip: `Week of ${formatDate(w.week)}: ${w.actions} actions, ${w.active_users} active user(s)`,
                  }))}
                />
                <p className="mt-2 text-xs text-slate-500">
                  Active users this week: <b className="text-slate-800">{data.usage.weeks[data.usage.weeks.length - 1]?.active_users ?? 0}</b>
                </p>
              </div>
            </Card>
            <Card>
              <CardHeader title="Opportunity radar" subtitle="Signals found and turned into pitch projects" />
              <div className="px-5 py-4">
                <HBarList
                  rows={data.radar.by_type.map((t) => ({
                    label: SIGNAL_TYPES.find((x) => x.value === t.type)?.label ?? t.type, value: t.found,
                    hint: t.converted ? `${t.converted} converted` : undefined,
                  }))}
                  empty="No radar signals in this period"
                />
              </div>
            </Card>
            <Card>
              <CardHeader title="Output ratings" subtitle="“Was this useful?” answers from AMs" />
              <table className="w-full text-sm">
                <tbody className="divide-y divide-slate-100 tabular-nums">
                  {data.feedback.map((f) => (
                    <tr key={f.target}>
                      <td className="px-5 py-2.5 text-slate-800">{TARGETS[f.target] ?? f.target}</td>
                      <td className="whitespace-nowrap px-2 py-2.5 text-right text-slate-500">{f.up} yes · {f.down} no</td>
                      <td className="px-5 py-2.5"><Meter value={f.satisfaction} /></td>
                    </tr>
                  ))}
                  {data.feedback.length === 0 && <tr><td className="px-5 py-3 text-slate-400">No ratings yet</td></tr>}
                </tbody>
              </table>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
