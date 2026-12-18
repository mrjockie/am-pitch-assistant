import { Suspense } from "react";
import { RadarView } from "@/components/radar-view";

export default function RadarSearchPage({ params }: PageProps<"/radar/[id]">) {
  return (
    <Suspense fallback={<p className="text-sm text-slate-400">Loading…</p>}>
      {params.then(({ id }) => (
        <RadarView id={id} />
      ))}
    </Suspense>
  );
}
