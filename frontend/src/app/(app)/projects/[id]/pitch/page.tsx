import { Suspense } from "react";
import { PitchView } from "@/components/pitch-view";

export default function PitchPage({ params }: PageProps<"/projects/[id]/pitch">) {
  return (
    <Suspense fallback={<p className="text-sm text-slate-400">Loading…</p>}>
      {params.then(({ id }) => (
        <PitchView projectId={id} />
      ))}
    </Suspense>
  );
}
