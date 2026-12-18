"use client";

import { useEffect, useRef, useState } from "react";
import { RoleGate } from "@/components/auth";
import { Badge, Button, Card, EmptyState, ErrorNote, Input, Label, Modal, PageHeader } from "@/components/ui";
import { api, type GlossaryTerm } from "@/lib/api";

type Draft = Omit<GlossaryTerm, "id" | "updated_at">;
const EMPTY: Draft = { term_en: "", term_id: "", keep_as_is: false, notes: "" };

export default function GlossaryPage() {
  return (
    <RoleGate roles={["admin"]}>
      <Glossary />
    </RoleGate>
  );
}

function Glossary() {
  const [terms, setTerms] = useState<GlossaryTerm[]>([]);
  const [filter, setFilter] = useState("");
  const [editing, setEditing] = useState<{ id?: string; draft: Draft } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  const load = () => api.glossary().then(setTerms).catch((e) => setError(e.message));
  useEffect(() => {
    load();
  }, []);

  const shown = terms.filter((t) => `${t.term_en} ${t.term_id}`.toLowerCase().includes(filter.toLowerCase()));

  async function save() {
    if (!editing) return;
    setError(null);
    try {
      if (editing.id) await api.updateTerm(editing.id, editing.draft);
      else await api.createTerm(editing.draft);
      setEditing(null);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
    }
  }

  async function importCsv(file: File) {
    const form = new FormData();
    form.append("file", file);
    try {
      const r = await api.importGlossary(form);
      setNotice(`Imported: ${r.created} new, ${r.updated} updated.`);
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Import failed");
    }
  }

  return (
    <>
      <PageHeader
        title="Bilingual glossary"
        subtitle="Preferred translations the deck and script generator must follow, so terminology stays consistent across AMs. Tick “keep as-is” for terms that should never be translated (API, credit scoring…)."
        action={
          <div className="flex gap-2">
            <a href={api.glossaryExportUrl}>
              <Button variant="secondary">Export CSV</Button>
            </a>
            <Button variant="secondary" onClick={() => fileRef.current?.click()}>
              Import CSV
            </Button>
            <input
              ref={fileRef}
              type="file"
              accept=".csv"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) importCsv(f);
                e.target.value = "";
              }}
            />
            <Button onClick={() => setEditing({ draft: { ...EMPTY } })}>Add term</Button>
          </div>
        }
      />
      <ErrorNote error={error} />
      {notice && <p className="mb-3 rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{notice}</p>}

      <Input className="mb-3 max-w-sm" placeholder="Filter…" value={filter} onChange={(e) => setFilter(e.target.value)} />

      {shown.length === 0 ? (
        <EmptyState title="No terms">Add terms one by one or import a CSV with columns term_en, term_id, keep_as_is, notes.</EmptyState>
      ) : (
        <Card className="overflow-hidden">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-2.5">English</th>
                <th className="px-4 py-2.5">Bahasa Indonesia</th>
                <th className="px-4 py-2.5">Notes</th>
                <th className="px-4 py-2.5" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {shown.map((t) => (
                <tr key={t.id} className="hover:bg-slate-50">
                  <td className="px-4 py-2.5 font-medium">{t.term_en}</td>
                  <td className="px-4 py-2.5">{t.keep_as_is ? <Badge tone="blue">keep as-is</Badge> : t.term_id}</td>
                  <td className="px-4 py-2.5 text-slate-500">{t.notes}</td>
                  <td className="space-x-1 whitespace-nowrap px-4 py-2.5 text-right">
                    <Button size="sm" variant="ghost" onClick={() => setEditing({ id: t.id, draft: { term_en: t.term_en, term_id: t.term_id, keep_as_is: t.keep_as_is, notes: t.notes } })}>
                      Edit
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={async () => {
                        if (confirm(`Delete “${t.term_en}”?`)) {
                          await api.deleteTerm(t.id);
                          load();
                        }
                      }}
                    >
                      Delete
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}

      <Modal open={!!editing} onClose={() => setEditing(null)} title={editing?.id ? "Edit term" : "Add term"}>
        {editing && (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              save();
            }}
          >
            <div>
              <Label>English term</Label>
              <Input value={editing.draft.term_en} onChange={(e) => setEditing({ ...editing, draft: { ...editing.draft, term_en: e.target.value } })} required />
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={editing.draft.keep_as_is} onChange={(e) => setEditing({ ...editing, draft: { ...editing.draft, keep_as_is: e.target.checked } })} />
              Keep as-is in Bahasa Indonesia (do not translate)
            </label>
            {!editing.draft.keep_as_is && (
              <div>
                <Label>Preferred Bahasa Indonesia term</Label>
                <Input value={editing.draft.term_id} onChange={(e) => setEditing({ ...editing, draft: { ...editing.draft, term_id: e.target.value } })} required />
              </div>
            )}
            <div>
              <Label hint="(optional)">Notes</Label>
              <Input value={editing.draft.notes ?? ""} onChange={(e) => setEditing({ ...editing, draft: { ...editing.draft, notes: e.target.value } })} />
            </div>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="secondary" onClick={() => setEditing(null)}>
                Cancel
              </Button>
              <Button type="submit">Save</Button>
            </div>
          </form>
        )}
      </Modal>
    </>
  );
}
