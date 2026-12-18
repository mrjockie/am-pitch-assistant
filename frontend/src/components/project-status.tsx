import { Badge } from "@/components/ui";
import type { ProjectStatus } from "@/lib/api";

const LABELS: Record<ProjectStatus, { label: string; tone: "gray" | "green" | "red" | "amber" | "blue" }> = {
  draft: { label: "Draft", tone: "gray" },
  researching: { label: "Researching…", tone: "blue" },
  research_failed: { label: "Research failed", tone: "red" },
  awaiting_confirmation: { label: "Needs your review", tone: "amber" },
  confirmed: { label: "Confirmed", tone: "green" },
};

export function ProjectStatusBadge({ status }: { status: ProjectStatus }) {
  const s = LABELS[status] ?? { label: status, tone: "gray" as const };
  return <Badge tone={s.tone}>{s.label}</Badge>;
}
