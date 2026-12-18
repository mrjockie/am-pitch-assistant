"use client";

import { Badge } from "@/components/ui";
import type { Version } from "@/lib/api";

export function VersionStatusBadge({ v }: { v: Version | null }) {
  if (!v) return <Badge>No file</Badge>;
  if (v.status === "failed") return <Badge tone="red" title={v.error ?? ""}>Failed</Badge>;
  if (v.status === "uploaded") return <Badge tone="blue">Queued</Badge>;
  if (v.status === "processing") return <Badge tone="blue">Processing…</Badge>;
  if (v.expired) return <Badge tone="amber">Expired</Badge>;
  return <Badge tone="green">Ready</Badge>;
}

export const FILE_ACCEPT = ".pdf,.pptx,.docx,.xlsx";

export function isBusy(v: Version | null | undefined) {
  return !!v && (v.status === "uploaded" || v.status === "processing");
}
