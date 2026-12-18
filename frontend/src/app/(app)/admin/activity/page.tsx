"use client";

import { useEffect, useState } from "react";
import { RoleGate } from "@/components/auth";
import { Badge, Button, Card, CardHeader, Modal, PageHeader, ProgressBar, Spinner } from "@/components/ui";
import { api, formatDate, type Job, type LLMCall, type LLMCallDetail, type SystemInfo } from "@/lib/api";

export default function ActivityPage() {
  return (
    <RoleGate roles={["admin"]}>
      <Activity />
    </RoleGate>
  );
}

const JOB_TONE = { queued: "blue", running: "blue", succeeded: "green", failed: "red" } as const;

function Activity() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [calls, setCalls] = useState<LLMCall[]>([]);
  const [sys, setSys] = useState<SystemInfo | null>(null);
  const [detail, setDetail] = useState<LLMCallDetail | null>(null);
  const [jobError, setJobError] = useState<Job | null>(null);

  const load = () => {
    api.jobs(30).then(setJobs);
    api.llmCalls(50).then(setCalls);
  };
  useEffect(() => {
    load();
    api.system().then(setSys);
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, []);

  return (
    <>
      <PageHeader title="Jobs & LLM log" subtitle="Background jobs and an audit log of every LLM call (personal data such as emails, phone numbers and NIK is masked before saving)." />

      {sys && (
        <Card className="mb-6">
          <CardHeader title="System" />
          <div className="grid gap-4 px-5 py-4 text-sm sm:grid-cols-4">
            <Info label="LLM provider" value={sys.llm_provider} warn={sys.llm_provider === "fake" ? "Offline demo mode: answers are extractive, not Claude" : undefined} />
            <Info label="Strong model" value={sys.llm_model_strong} />
            <Info label="Fast model" value={sys.llm_model_fast} />
            <Info label="Embeddings" value={sys.embeddings_provider} warn={sys.embeddings_provider === "hash" ? "Keyword-only fallback; use TEI (bge-m3) for semantic search" : undefined} />
            <Info label="Slide rendering" value={sys.libreoffice ? "LibreOffice available" : "LibreOffice missing"} />
            <div className="sm:col-span-3">
              <p className="text-slate-500">Prompt templates</p>
              <div className="mt-1 flex flex-wrap gap-1.5">
                {sys.prompts.map((p) => (
                  <Badge key={p.name} title={p.description}>
                    {p.name} v{p.version} · {p.tier}
                  </Badge>
                ))}
              </div>
            </div>
          </div>
        </Card>
      )}

      <div className="grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader title="Recent jobs" />
          <ul className="divide-y divide-slate-100">
            {jobs.map((j) => (
              <li key={j.id} className="px-5 py-3 text-sm">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{j.type}</span>
                  <Badge tone={JOB_TONE[j.status]}>{j.status}</Badge>
                </div>
                <div className="mt-1 flex items-center gap-3 text-xs text-slate-500">
                  <span>{formatDate(j.created_at, true)}</span>
                  <span className="flex-1 truncate">{j.message}</span>
                  {j.error && (
                    <button className="text-brand-600 hover:underline" onClick={() => setJobError(j)}>
                      error
                    </button>
                  )}
                </div>
                {j.status === "running" && (
                  <div className="mt-2">
                    <ProgressBar value={j.progress} />
                  </div>
                )}
              </li>
            ))}
            {jobs.length === 0 && <li className="px-5 py-6 text-center text-sm text-slate-500">No jobs yet</li>}
          </ul>
        </Card>

        <Card>
          <CardHeader title="LLM calls" />
          <ul className="divide-y divide-slate-100">
            {calls.map((c) => (
              <li key={c.id} className="flex items-center gap-3 px-5 py-2.5 text-sm">
                <div className="min-w-0 flex-1">
                  <p className="font-medium">
                    {c.prompt_name} <span className="text-xs font-normal text-slate-400">v{c.prompt_version}</span>
                  </p>
                  <p className="text-xs text-slate-500">
                    {formatDate(c.created_at, true)} · {c.model} · {c.latency_ms ?? "?"} ms · {c.tokens_in ?? 0}/{c.tokens_out ?? 0} tokens
                  </p>
                </div>
                <Badge tone={c.status === "ok" ? "green" : "red"}>{c.status}</Badge>
                <Button size="sm" variant="ghost" onClick={() => api.llmCall(c.id).then(setDetail)}>
                  View
                </Button>
              </li>
            ))}
            {calls.length === 0 && <li className="px-5 py-6 text-center text-sm text-slate-500">No LLM calls yet</li>}
          </ul>
        </Card>
      </div>

      <Modal open={!!detail} onClose={() => setDetail(null)} title={detail ? `${detail.prompt_name} v${detail.prompt_version}` : ""} wide>
        {detail ? (
          <div className="space-y-3 text-sm">
            {detail.error && <p className="text-brand-700">{detail.error}</p>}
            <Block title="System prompt" text={detail.request_redacted.system ?? ""} />
            <Block title="User message" text={detail.request_redacted.user ?? ""} />
            <Block title="Response" text={JSON.stringify(detail.response_redacted, null, 2)} />
          </div>
        ) : (
          <Spinner />
        )}
      </Modal>
      <Modal open={!!jobError} onClose={() => setJobError(null)} title="Job error" wide>
        <pre className="max-h-[60vh] overflow-auto whitespace-pre-wrap rounded bg-slate-50 p-3 text-xs">{jobError?.error}</pre>
      </Modal>
    </>
  );
}

function Info({ label, value, warn }: { label: string; value: string; warn?: string }) {
  return (
    <div>
      <p className="text-slate-500">{label}</p>
      <p className="font-medium">{value}</p>
      {warn && <p className="text-xs text-amber-700">{warn}</p>}
    </div>
  );
}

function Block({ title, text }: { title: string; text: string }) {
  return (
    <div>
      <p className="mb-1 text-xs font-semibold uppercase tracking-wider text-slate-400">{title}</p>
      <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded bg-slate-50 p-3 text-xs">{text}</pre>
    </div>
  );
}
