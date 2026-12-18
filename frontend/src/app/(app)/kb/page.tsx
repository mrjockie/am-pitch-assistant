"use client";

import { useEffect, useMemo, useState } from "react";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorNote, PageHeader, Select, Textarea, cx } from "@/components/ui";
import { api, formatLocation, type AskResult, type Hit, type Toolkit } from "@/lib/api";

const EXAMPLES = [
  "How does TelcoScore help multifinance companies with thin-file applicants?",
  "Apa saja use case LokaSight untuk pemerintah daerah?",
  "What does VeriFi check to prevent account takeover?",
  "Berapa tingkat keberhasilan pengiriman OTP SMSBank Connect?",
];

export default function AskPage() {
  const [toolkits, setToolkits] = useState<Toolkit[]>([]);
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<"ask" | "search">("ask");
  const [product, setProduct] = useState("");
  const [industry, setIndustry] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [answer, setAnswer] = useState<AskResult | null>(null);
  const [hits, setHits] = useState<Hit[] | null>(null);

  useEffect(() => {
    api.toolkits().then(setToolkits).catch(() => undefined);
  }, []);

  const industries = useMemo(
    () => Array.from(new Set(toolkits.flatMap((t) => t.industries))).sort(),
    [toolkits],
  );

  async function run(e?: React.FormEvent, q = query) {
    e?.preventDefault();
    if (!q.trim()) return;
    setLoading(true);
    setError(null);
    setAnswer(null);
    setHits(null);
    const body = { query: q, toolkit_ids: product ? [product] : undefined, industries: industry ? [industry] : undefined, k: 8 };
    try {
      if (mode === "ask") setAnswer(await api.ask(body));
      else setHits(await api.search(body));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Request failed");
    } finally {
      setLoading(false);
    }
  }

  const citedIds = new Set(answer?.citations.map((c) => c.chunk_id));

  return (
    <>
      <PageHeader
        title="Ask the knowledge base"
        subtitle="Answers come only from current, non-expired sales toolkits. Every statement cites its source page or slide. If the toolkits don't cover it, the answer says so."
      />

      <Card>
        <form onSubmit={run} className="space-y-3 p-5">
          <Textarea
            rows={3}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Ask in Bahasa Indonesia or English…"
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) run();
            }}
          />
          <div className="flex flex-wrap items-center gap-3">
            <div className="inline-flex rounded-md border border-slate-300 p-0.5 text-sm">
              {(["ask", "search"] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setMode(m)}
                  className={cx("rounded px-3 py-1", mode === m ? "bg-slate-900 text-white" : "text-slate-600")}
                >
                  {m === "ask" ? "Answer with AI" : "Search passages only"}
                </button>
              ))}
            </div>
            <Select value={product} onChange={(e) => setProduct(e.target.value)} aria-label="Filter by product">
              <option value="">All products</option>
              {toolkits.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.product_name}
                </option>
              ))}
            </Select>
            <Select value={industry} onChange={(e) => setIndustry(e.target.value)} aria-label="Filter by industry">
              <option value="">All industries</option>
              {industries.map((i) => (
                <option key={i} value={i}>
                  {i}
                </option>
              ))}
            </Select>
            <Button type="submit" loading={loading} className="ml-auto">
              {mode === "ask" ? "Ask" : "Search"}
            </Button>
          </div>
          {!answer && !hits && !loading && (
            <div className="flex flex-wrap gap-2 pt-1">
              {EXAMPLES.map((ex) => (
                <button
                  key={ex}
                  type="button"
                  onClick={() => {
                    setQuery(ex);
                    run(undefined, ex);
                  }}
                  className="rounded-full border border-slate-200 px-3 py-1 text-xs text-slate-600 hover:border-brand-500 hover:text-brand-700"
                >
                  {ex}
                </button>
              ))}
            </div>
          )}
        </form>
      </Card>

      <div className="mt-6 space-y-6">
        <ErrorNote error={error} />

        {answer && (
          <Card>
            <CardHeader
              title="Answer"
              action={answer.answer_found ? <Badge tone="green">Grounded in toolkits</Badge> : <Badge tone="amber">Not found in toolkits</Badge>}
            />
            <div className="px-5 py-4">
              <p className="whitespace-pre-wrap text-sm leading-relaxed">{answer.answer}</p>
              {answer.citations.length > 0 && (
                <div className="mt-4 border-t border-slate-100 pt-3">
                  <p className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-400">Sources</p>
                  <ol className="space-y-1 text-sm">
                    {answer.citations.map((c, i) => (
                      <li key={c.chunk_id} className="text-slate-600">
                        <span className="mr-1 font-mono text-xs text-slate-400">[{i + 1}]</span>
                        {c.citation}
                      </li>
                    ))}
                  </ol>
                </div>
              )}
              {answer.dropped_citations.length > 0 && (
                <p className="mt-3 text-xs text-amber-700">
                  Removed {answer.dropped_citations.length} citation(s) that did not match a retrieved passage.
                </p>
              )}
            </div>
          </Card>
        )}

        {(hits || answer) && (
          <div>
            <h2 className="mb-2 text-sm font-semibold text-slate-700">
              {answer ? "Passages the answer was allowed to use" : "Matching passages"}
            </h2>
            {(hits ?? answer?.passages ?? []).length === 0 ? (
              <EmptyState title="No matching toolkit content">Try other words, or check that the toolkit is uploaded and not expired.</EmptyState>
            ) : (
              <div className="space-y-3">
                {(hits ?? answer!.passages).map((h) => (
                  <PassageCard key={h.chunk_id} hit={h} cited={citedIds.has(h.chunk_id)} />
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </>
  );
}

function PassageCard({ hit, cited }: { hit: Hit; cited: boolean }) {
  const [open, setOpen] = useState(false);
  const long = hit.text.length > 420;
  return (
    <Card className={cx("px-4 py-3", cited && "border-emerald-300")}>
      <div className="mb-1.5 flex flex-wrap items-center gap-2 text-xs">
        <span className="font-semibold text-slate-800">{hit.product_name}</span>
        <Badge>v{hit.version_no}</Badge>
        <span className="text-slate-500">
          {hit.filename} · {formatLocation(hit.location)}
          {hit.location.section_title && hit.location.kind !== "sheet" ? ` · ${hit.location.section_title}` : ""}
        </span>
        {cited && <Badge tone="green">cited</Badge>}
        <span className="ml-auto font-mono text-slate-400" title="Rank in vector search / full-text search">
          v#{hit.vector_rank ?? "–"} · t#{hit.text_rank ?? "–"}
        </span>
      </div>
      <p className="whitespace-pre-wrap text-sm text-slate-700">{open || !long ? hit.text : hit.text.slice(0, 420) + "…"}</p>
      {long && (
        <button className="mt-1 text-xs text-brand-600 hover:underline" onClick={() => setOpen(!open)}>
          {open ? "Show less" : "Show more"}
        </button>
      )}
    </Card>
  );
}
