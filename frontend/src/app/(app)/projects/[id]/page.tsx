import { Suspense } from "react";
import { ProjectView } from "@/components/project-view";

export default function ProjectPage({ params }: PageProps<"/projects/[id]">) {
  return (
    <Suspense fallback={<p className="text-sm text-slate-400">Loading…</p>}>
      {params.then(({ id }) => (
        <ProjectView id={id} />
      ))}
    </Suspense>
  );
}
