"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { RoleGate } from "@/components/auth";
import { VersionStatusBadge, isBusy } from "@/components/toolkit-status";
import { UploadModal } from "@/components/upload-modal";
import { Badge, Button, Card, CardHeader, ErrorNote, Input, Label, Modal, PageHeader, Spinner, TagInput, cx } from "@/components/ui";
import { api, formatDate, formatLocation, type Chunk, type Slide, type ToolkitDetail, type Version } from "@/lib/api";

export function ToolkitDetailView({ id }: { id: string }) {
  return (
    <RoleGate roles={["admin"]}>
      <Detail id={id} />
    </RoleGate>
  );
}

function Detail({ id }: { id: string }) {
  const [tk, setTk] = useState<ToolkitDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [viewVersion, setViewVersion] = useState<Version | null>(null);

  const load = useCallback(() => {
    api.toolkit(id).then(setTk).catch((e) => setError(e.message));
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  const busy = tk?.versions.some((v) => isBusy(v));
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [busy, load]);

  if (error) return <ErrorNote error={error} />;
  if (!tk) return <Spinner className="h-6 w-6 text-slate-400" />;

  const current = tk.current_version;

  return (
    <>
      <Link href="/admin/toolkits" className="text-sm text-slate-500 hover:text-brand-600">
        ← All toolkits
      </Link>
      <PageHeader
        title={tk.product_name}
        subtitle={
          <span className="flex flex-wrap items-center gap-2">
            <VersionStatusBadge v={current ?? tk.latest_version} />
            {tk.searchable ? <Badge tone="green">Used for answers</Badge> : <Badge tone="amber">Not used for answers</Badge>}
            {tk.retired && <Badge>Retired</Badge>}
          </span>
        }
        action={
          <div className="flex gap-2">
            <Button variant="secondary" onClick={() => setUploadOpen(true)}>
              Upload new version
            </Button>
            <Button
              variant={tk.retired ? "secondary" : "danger"}
              onClick={async () => {
                if (!tk.retired && !confirm(`Retire ${tk.product_name}? It will no longer be used for answers or decks.`)) return;
                setTk(await api.updateToolkit(tk.id, { retired: !tk.retired }));
              }}
            >
              {tk.retired ? "Restore" : "Retire"}
            </Button>
          </div>
        }
      />

      <div className="grid gap-6 lg:grid-cols-5">
        <div className="lg:col-span-3">
          <TagsCard tk={tk} onSaved={setTk} />
        </div>
        <div className="space-y-6 lg:col-span-2">
          {current && <CurrentVersionCard v={current} onChanged={load} />}
        </div>
      </div>

      <Card className="mt-6">
        <CardHeader title="Version history" subtitle="A newer processed version replaces the older one for retrieval. Older versions stay archived." />
        <table className="w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs uppercase tracking-wider text-slate-500">
            <tr>
              <th className="px-4 py-2">Version</th>
              <th className="px-4 py-2">File</th>
              <th className="px-4 py-2">Status</th>
              <th className="px-4 py-2">Uploaded</th>
              <th className="px-4 py-2">Valid until</th>
              <th className="px-4 py-2 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {tk.versions.map((v) => (
              <tr key={v.id}>
                <td className="px-4 py-2.5">
                  <span className="font-medium">{v.version_label}</span>
                  {v.is_current && (
                    <span className="ml-2">
                      <Badge tone="green">Current</Badge>
                    </span>
                  )}
                  {v.archived_at && !v.is_current && <span className="ml-2 text-xs text-slate-400">archived</span>}
                </td>
                <td className="max-w-[240px] truncate px-4 py-2.5 text-slate-600" title={v.filename}>
                  <a href={api.downloadUrl(v.id)} className="hover:text-brand-700 hover:underline">
                    {v.filename}
                  </a>
                  <span className="block text-xs text-slate-400">
                    {v.mime.toUpperCase()} · {v.page_count ?? "?"} {v.mime === "xlsx" ? "sheets" : v.mime === "pptx" ? "slides" : "pages"} · {v.chunk_count} chunks
                  </span>
                </td>
                <td className="px-4 py-2.5">
                  <VersionStatusBadge v={v} />
                  {v.error && <p className="mt-1 max-w-[220px] text-xs text-brand-700">{v.error}</p>}
                </td>
                <td className="px-4 py-2.5 text-slate-600">{formatDate(v.created_at, true)}</td>
                <td className="px-4 py-2.5 text-slate-600">{v.valid_until ? formatDate(v.valid_until) : "—"}</td>
                <td className="space-x-1 whitespace-nowrap px-4 py-2.5 text-right">
                  {v.status === "ready" && (
                    <Button size="sm" variant="ghost" onClick={() => setViewVersion(v)}>
                      View content
                    </Button>
                  )}
                  {v.status === "ready" && !v.is_current && (
                    <Button size="sm" variant="secondary" onClick={async () => { await api.makeCurrent(v.id); load(); }}>
                      Make current
                    </Button>
                  )}
                  {!isBusy(v) && (
                    <Button size="sm" variant="ghost" onClick={async () => { await api.reprocess(v.id); load(); }}>
                      Reprocess
                    </Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <UploadModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        toolkit={tk}
        onUploaded={() => {
          setUploadOpen(false);
          load();
        }}
      />
      {viewVersion && <ContentModal v={viewVersion} onClose={() => setViewVersion(null)} />}
    </>
  );
}

function TagsCard({ tk, onSaved }: { tk: ToolkitDetail; onSaved: (t: ToolkitDetail) => void }) {
  const suggestion = tk.current_version?.suggested_tags ?? tk.latest_version?.suggested_tags ?? null;
  const [productName, setProductName] = useState(tk.product_name);
  const [category, setCategory] = useState(tk.category ?? "");
  const [owner, setOwner] = useState(tk.owner ?? "");
  const [industries, setIndustries] = useState(tk.industries);
  const [personas, setPersonas] = useState(tk.personas);
  const [useCases, setUseCases] = useState(tk.use_cases);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function save(confirm: boolean) {
    setSaving(true);
    setError(null);
    try {
      onSaved(
        await api.updateToolkit(tk.id, {
          product_name: productName,
          category: category || null,
          owner: owner || null,
          industries,
          personas,
          use_cases: useCases,
          tags_confirmed: confirm ? true : tk.tags_confirmed,
        }),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card>
      <CardHeader
        title="Product tags"
        subtitle="Used to filter retrieval by product, industry and persona."
        action={tk.tags_confirmed ? <Badge tone="green">Confirmed</Badge> : <Badge tone="amber">Awaiting confirmation</Badge>}
      />
      <div className="space-y-4 px-5 py-4">
        {suggestion?.error && <p className="text-xs text-amber-700">{suggestion.error}</p>}
        {suggestion?.summary && (
          <p className="rounded-md bg-sky-50 px-3 py-2 text-sm text-sky-800">
            <span className="font-medium">AI summary:</span> {suggestion.summary}
          </p>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <Label>Product name</Label>
            <Input value={productName} onChange={(e) => setProductName(e.target.value)} />
            {suggestion?.product_name && suggestion.product_name !== productName && (
              <button className="mt-1 text-xs text-sky-700 hover:underline" onClick={() => setProductName(suggestion.product_name!)}>
                Use suggestion: {suggestion.product_name}
              </button>
            )}
          </div>
          <div>
            <Label>Category</Label>
            <Input value={category} onChange={(e) => setCategory(e.target.value)} placeholder="e.g. Data & Analytics" />
            {suggestion?.category && suggestion.category !== category && (
              <button className="mt-1 text-xs text-sky-700 hover:underline" onClick={() => setCategory(suggestion.category!)}>
                Use suggestion: {suggestion.category}
              </button>
            )}
          </div>
        </div>
        <div>
          <Label>Target industries</Label>
          <TagInput value={industries} onChange={setIndustries} placeholder="Type and press Enter" suggestions={suggestion?.industries ?? []} />
        </div>
        <div>
          <Label>Target personas</Label>
          <TagInput value={personas} onChange={setPersonas} placeholder="e.g. CRO, Head of Risk" suggestions={suggestion?.personas ?? []} />
        </div>
        <div>
          <Label>Use cases</Label>
          <TagInput value={useCases} onChange={setUseCases} placeholder="Short phrases" suggestions={suggestion?.use_cases ?? []} />
        </div>
        <div>
          <Label>Owner</Label>
          <Input value={owner} onChange={(e) => setOwner(e.target.value)} placeholder="Product team owner" />
        </div>
        <ErrorNote error={error} />
        <div className="flex justify-end gap-2">
          <Button variant="secondary" loading={saving} onClick={() => save(false)}>
            Save
          </Button>
          {!tk.tags_confirmed && (
            <Button loading={saving} onClick={() => save(true)}>
              Save &amp; confirm tags
            </Button>
          )}
        </div>
      </div>
    </Card>
  );
}

function CurrentVersionCard({ v, onChanged }: { v: Version; onChanged: () => void }) {
  const [validUntil, setValidUntil] = useState(v.valid_until ?? "");
  const [saving, setSaving] = useState(false);
  return (
    <Card>
      <CardHeader title="Current version" subtitle={`${v.version_label} · ${v.filename}`} />
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 px-5 py-4 text-sm">
        <dt className="text-slate-500">Language</dt>
        <dd>{v.language === "id" ? "Bahasa Indonesia" : v.language === "en" ? "English" : "—"}</dd>
        <dt className="text-slate-500">Chunks indexed</dt>
        <dd>{v.chunk_count}</dd>
        <dt className="text-slate-500">{v.mime === "pptx" ? "Slides" : v.mime === "xlsx" ? "Sheets" : "Pages"}</dt>
        <dd>{v.page_count ?? "—"}</dd>
        <dt className="text-slate-500">Images found</dt>
        <dd>{v.image_count ?? "—"}</dd>
      </dl>
      <div className="border-t border-slate-100 px-5 py-4">
        <Label hint="(expired toolkits are never used)">Valid until</Label>
        <div className="flex gap-2">
          <Input type="date" value={validUntil} onChange={(e) => setValidUntil(e.target.value)} />
          <Button
            variant="secondary"
            loading={saving}
            onClick={async () => {
              setSaving(true);
              await api.updateVersion(v.id, validUntil ? { valid_until: validUntil } : { clear_valid_until: true });
              setSaving(false);
              onChanged();
            }}
          >
            Save
          </Button>
        </div>
        {v.expired && <p className="mt-2 text-xs text-amber-700">This version has expired and is excluded from search.</p>}
      </div>
    </Card>
  );
}

function ContentModal({ v, onClose }: { v: Version; onClose: () => void }) {
  const [tab, setTab] = useState<"chunks" | "slides">("chunks");
  const [chunks, setChunks] = useState<Chunk[] | null>(null);
  const [slides, setSlides] = useState<Slide[] | null>(null);

  useEffect(() => {
    api.chunks(v.id).then(setChunks);
    api.slides(v.id).then(setSlides);
  }, [v.id]);

  const withImages = slides?.filter((s) => s.has_image) ?? [];

  return (
    <Modal open onClose={onClose} title={`${v.filename} (${v.version_label})`} wide>
      <div className="mb-3 inline-flex rounded-md border border-slate-300 p-0.5 text-sm">
        <button className={cx("rounded px-3 py-1", tab === "chunks" ? "bg-slate-900 text-white" : "text-slate-600")} onClick={() => setTab("chunks")}>
          Extracted text ({chunks?.length ?? "…"})
        </button>
        <button className={cx("rounded px-3 py-1", tab === "slides" ? "bg-slate-900 text-white" : "text-slate-600")} onClick={() => setTab("slides")}>
          Slide images ({withImages.length})
        </button>
      </div>
      <div className="max-h-[65vh] overflow-y-auto">
        {tab === "chunks" &&
          (chunks ? (
            <div className="space-y-2">
              {chunks.map((c) => (
                <div key={c.id} className="rounded-md border border-slate-200 p-3">
                  <p className="mb-1 text-xs font-medium text-slate-500">
                    #{c.ordinal + 1} · {formatLocation(c.location)}
                    {c.location.section_title && c.location.kind !== "sheet" ? ` · ${c.location.section_title}` : ""}
                  </p>
                  <p className="whitespace-pre-wrap text-sm text-slate-700">{c.text}</p>
                </div>
              ))}
            </div>
          ) : (
            <Spinner />
          ))}
        {tab === "slides" &&
          (withImages.length ? (
            <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
              {withImages.map((s) => (
                <figure key={s.id} className="overflow-hidden rounded-md border border-slate-200">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={api.slideImageUrl(s.id)} alt={s.title ?? `Slide ${s.slide_no}`} className="w-full bg-slate-100" loading="lazy" />
                  <figcaption className="truncate px-2 py-1 text-xs text-slate-600">
                    {s.slide_no}. {s.title}
                  </figcaption>
                </figure>
              ))}
            </div>
          ) : (
            <p className="text-sm text-slate-500">
              No slide images for this file. Images are rendered for PPTX and PDF toolkits when LibreOffice is available on the worker.
            </p>
          ))}
      </div>
    </Modal>
  );
}
