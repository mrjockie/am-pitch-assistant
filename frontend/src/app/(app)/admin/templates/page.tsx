"use client";

import { useEffect, useState } from "react";
import { RoleGate } from "@/components/auth";
import { Badge, Button, Card, CardHeader, EmptyState, ErrorNote, Input, Label, Modal, PageHeader } from "@/components/ui";
import { api, formatDate, type DeckTemplate } from "@/lib/api";

export default function TemplatesPage() {
  return (
    <RoleGate roles={["admin"]}>
      <Templates />
    </RoleGate>
  );
}

function Templates() {
  const [templates, setTemplates] = useState<DeckTemplate[]>([]);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const load = () => api.templates().then(setTemplates).catch((e) => setError(e.message));
  useEffect(() => {
    load();
  }, []);

  return (
    <>
      <PageHeader
        title="Deck templates"
        subtitle="Upload the official Telkomsel master template (.pptx/.potx). The deck generator (Phase 3) fills its layouts by name. If no template is uploaded, a clean default template is used."
        action={<Button onClick={() => setOpen(true)}>Upload template</Button>}
      />
      <ErrorNote error={error} />
      {templates.length === 0 ? (
        <EmptyState title="No template uploaded yet">The generator will use a clean default template until you upload one.</EmptyState>
      ) : (
        <div className="space-y-4">
          {templates.map((t) => (
            <Card key={t.id}>
              <CardHeader
                title={
                  <span className="flex items-center gap-2">
                    {t.name} {t.is_default && <Badge tone="green">Default</Badge>}
                  </span>
                }
                subtitle={`Uploaded ${formatDate(t.created_at, true)} · ${t.layouts.length} layouts`}
                action={
                  <div className="flex gap-2">
                    <a href={api.templateDownloadUrl(t.id)}>
                      <Button size="sm" variant="ghost">
                        Download
                      </Button>
                    </a>
                    {!t.is_default && (
                      <>
                        <Button size="sm" variant="secondary" onClick={async () => { await api.setDefaultTemplate(t.id); load(); }}>
                          Make default
                        </Button>
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={async () => {
                            if (confirm(`Delete template “${t.name}”?`)) {
                              await api.deleteTemplate(t.id);
                              load();
                            }
                          }}
                        >
                          Delete
                        </Button>
                      </>
                    )}
                  </div>
                }
              />
              <div className="flex flex-wrap gap-2 px-5 py-3">
                {t.layouts.map((l) => (
                  <span key={l.index} className="rounded border border-slate-200 px-2 py-1 text-xs text-slate-600" title={l.placeholders.map((p) => `${p.type} (${p.name})`).join("\n")}>
                    {l.index}. {l.name} <span className="text-slate-400">· {l.placeholders.length} placeholders</span>
                  </span>
                ))}
              </div>
            </Card>
          ))}
        </div>
      )}
      <UploadTemplateModal open={open} onClose={() => setOpen(false)} onDone={() => { setOpen(false); load(); }} />
    </>
  );
}

function UploadTemplateModal({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [makeDefault, setMakeDefault] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <Modal open={open} onClose={onClose} title="Upload deck template">
      <form
        className="space-y-4"
        onSubmit={async (e) => {
          e.preventDefault();
          if (!file) return;
          setLoading(true);
          setError(null);
          const form = new FormData();
          form.append("file", file);
          form.append("name", name || file.name.replace(/\.(pptx|potx)$/i, ""));
          form.append("make_default", String(makeDefault));
          try {
            await api.uploadTemplate(form);
            onDone();
          } catch (err) {
            setError(err instanceof Error ? err.message : "Upload failed");
          } finally {
            setLoading(false);
          }
        }}
      >
        <div>
          <Label>Template file</Label>
          <input type="file" accept=".pptx,.potx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="block w-full text-sm" required />
        </div>
        <div>
          <Label>Name</Label>
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Telkomsel Master 2026" />
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={makeDefault} onChange={(e) => setMakeDefault(e.target.checked)} />
          Use as default template
        </label>
        <ErrorNote error={error} />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={loading} disabled={!file}>
            Upload
          </Button>
        </div>
      </form>
    </Modal>
  );
}
