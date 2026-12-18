"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { RoleGate } from "@/components/auth";
import { VersionStatusBadge, isBusy } from "@/components/toolkit-status";
import { UploadModal } from "@/components/upload-modal";
import { Badge, Button, Card, EmptyState, ErrorNote, PageHeader, Spinner } from "@/components/ui";
import { api, formatDate, type Toolkit } from "@/lib/api";

export default function ToolkitsPage() {
  return (
    <RoleGate roles={["admin"]}>
      <ToolkitList />
    </RoleGate>
  );
}

function ToolkitList() {
  const [toolkits, setToolkits] = useState<Toolkit[] | null>(null);
  const [showRetired, setShowRetired] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api.toolkits(showRetired).then(setToolkits).catch((e) => setError(e.message));
  }, [showRetired]);

  useEffect(() => {
    load();
  }, [load]);

  // poll while anything is processing
  const busy = toolkits?.some((t) => isBusy(t.latest_version));
  useEffect(() => {
    if (!busy) return;
    const id = setInterval(load, 2000);
    return () => clearInterval(id);
  }, [busy, load]);

  return (
    <>
      <PageHeader
        title="Sales toolkits"
        subtitle="Official product material used for every answer, solution and deck. Only the current, non-expired version of each toolkit is used."
        action={<Button onClick={() => setUploadOpen(true)}>Upload toolkit</Button>}
      />
      <ErrorNote error={error} />

      <div className="mb-3 flex items-center justify-end">
        <label className="flex items-center gap-2 text-sm text-slate-600">
          <input type="checkbox" checked={showRetired} onChange={(e) => setShowRetired(e.target.checked)} />
          Show retired
        </label>
      </div>

      {!toolkits ? (
        <div className="flex justify-center py-12 text-slate-400">
          <Spinner className="h-6 w-6" />
        </div>
      ) : toolkits.length === 0 ? (
        <EmptyState title="No toolkits yet">Upload a PDF, PPTX, DOCX or XLSX sales toolkit to get started.</EmptyState>
      ) : (
        <Card className="overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-2.5">Product</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Current version</th>
                <th className="px-4 py-2.5">Industries</th>
                <th className="px-4 py-2.5">Valid until</th>
                <th className="px-4 py-2.5">Tags</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {toolkits.map((t) => {
                const v = t.current_version;
                const latest = t.latest_version;
                const pendingNew = latest && v && latest.id !== v.id;
                return (
                  <tr key={t.id} className="hover:bg-slate-50">
                    <td className="px-4 py-3">
                      <Link href={`/admin/toolkits/${t.id}`} className="font-medium text-slate-900 hover:text-brand-700">
                        {t.product_name}
                      </Link>
                      {t.retired && <Badge>Retired</Badge>}
                      <p className="text-xs text-slate-500">{t.category ?? "No category"}</p>
                    </td>
                    <td className="px-4 py-3">
                      <VersionStatusBadge v={v ?? latest} />
                      {pendingNew && (
                        <div className="mt-1">
                          <span className="text-xs text-slate-500">new: </span>
                          <VersionStatusBadge v={latest} />
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      {v ? (
                        <>
                          <span className="font-medium">{v.version_label}</span>
                          <span className="block max-w-[220px] truncate text-xs text-slate-500" title={v.filename}>
                            {v.filename} · {v.chunk_count} chunks
                          </span>
                        </>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex max-w-[260px] flex-wrap gap-1">
                        {t.industries.slice(0, 4).map((i) => (
                          <Badge key={i}>{i}</Badge>
                        ))}
                        {t.industries.length > 4 && <Badge>+{t.industries.length - 4}</Badge>}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-slate-600">{v?.valid_until ? formatDate(v.valid_until) : "No expiry"}</td>
                    <td className="px-4 py-3">
                      {t.tags_confirmed ? <Badge tone="green">Confirmed</Badge> : <Badge tone="amber">To confirm</Badge>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Card>
      )}

      <UploadModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        onUploaded={() => {
          setUploadOpen(false);
          load();
        }}
      />
    </>
  );
}
