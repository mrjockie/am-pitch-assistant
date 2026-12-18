import { Suspense } from "react";
import { ToolkitDetailView } from "@/components/toolkit-detail";

export default function ToolkitPage({ params }: PageProps<"/admin/toolkits/[id]">) {
  return (
    <Suspense fallback={<p className="text-sm text-slate-400">Loading…</p>}>
      {params.then(({ id }) => (
        <ToolkitDetailView id={id} />
      ))}
    </Suspense>
  );
}
