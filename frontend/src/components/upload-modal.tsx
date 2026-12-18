"use client";

import { useState } from "react";
import { FILE_ACCEPT } from "@/components/toolkit-status";
import { Button, ErrorNote, Input, Label, Modal } from "@/components/ui";
import { api } from "@/lib/api";

export function UploadModal({
  open,
  onClose,
  onUploaded,
  toolkit,
}: {
  open: boolean;
  onClose: () => void;
  onUploaded: () => void;
  toolkit?: { id: string; product_name: string };
}) {
  const [file, setFile] = useState<File | null>(null);
  const [product, setProduct] = useState("");
  const [label, setLabel] = useState("");
  const [validUntil, setValidUntil] = useState("");
  const [owner, setOwner] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    setLoading(true);
    setError(null);
    const form = new FormData();
    form.append("file", file);
    if (toolkit) form.append("toolkit_id", toolkit.id);
    else if (product.trim()) form.append("product_name", product.trim());
    if (label.trim()) form.append("version_label", label.trim());
    if (validUntil) form.append("valid_until", validUntil);
    if (owner.trim() && !toolkit) form.append("owner", owner.trim());
    try {
      await api.upload(form);
      setFile(null);
      setProduct("");
      setLabel("");
      setValidUntil("");
      setOwner("");
      onUploaded();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <Modal open={open} onClose={onClose} title={toolkit ? `Upload new version of ${toolkit.product_name}` : "Upload sales toolkit"}>
      <form onSubmit={submit} className="space-y-4">
        <div>
          <Label hint="PDF, PPTX, DOCX or XLSX">File</Label>
          <input
            type="file"
            accept={FILE_ACCEPT}
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="block w-full text-sm file:mr-3 file:rounded-md file:border-0 file:bg-slate-100 file:px-3 file:py-2 file:text-sm hover:file:bg-slate-200"
            required
          />
        </div>
        {!toolkit && (
          <>
            <div>
              <Label hint="(defaults to the file name)">Product name</Label>
              <Input value={product} onChange={(e) => setProduct(e.target.value)} placeholder="e.g. TelcoScore" />
            </div>
            <div>
              <Label hint="(optional)">Owner</Label>
              <Input value={owner} onChange={(e) => setOwner(e.target.value)} placeholder="e.g. Product - Credit Scoring" />
            </div>
          </>
        )}
        <div className="grid grid-cols-2 gap-3">
          <div>
            <Label hint="(optional)">Version label</Label>
            <Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="e.g. v2.1" />
          </div>
          <div>
            <Label hint="(optional)">Valid until</Label>
            <Input type="date" value={validUntil} onChange={(e) => setValidUntil(e.target.value)} />
          </div>
        </div>
        {toolkit && (
          <p className="rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-600">
            When processing finishes, this version becomes current and the previous one is archived (you can roll back).
          </p>
        )}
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
