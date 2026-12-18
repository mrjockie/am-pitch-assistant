"use client";

import { useState } from "react";
import { cx } from "@/components/ui";
import { api, type FeedbackTarget } from "@/lib/api";

const NAMES: Record<FeedbackTarget, string> = { research: "research", solution: "solution", deck: "deck", script: "script" };

/** "Was this useful?" — ratings go to the prompt-quality review and (with comments) guide later drafts. */
export function RateOutput({ projectId, target, draftId }: { projectId: string; target: FeedbackTarget; draftId?: string }) {
  const [rating, setRating] = useState<1 | -1 | null>(null);
  const [comment, setComment] = useState("");
  const [state, setState] = useState<"idle" | "asking" | "saving" | "done" | "error">("idle");

  const send = async (r: 1 | -1, text = "") => {
    setState("saving");
    try {
      await api.giveFeedback(projectId, { target, rating: r, comment: text || undefined, draft_id: draftId });
      setState("done");
    } catch {
      setState("error");
    }
  };
  const pick = (r: 1 | -1) => {
    setRating(r);
    if (r === 1) send(1);
    else setState("asking");
  };

  if (state === "done") return <p className="text-xs text-slate-500" role="status">Thank you — your rating helps improve the {NAMES[target]}.</p>;
  return (
    <div className="text-xs text-slate-500" data-testid={`rate-${target}`}>
      <div className="flex items-center gap-2">
        <span>Was this {NAMES[target]} useful?</span>
        {([1, -1] as const).map((r) => (
          <button
            key={r}
            type="button"
            disabled={state === "saving"}
            onClick={() => pick(r)}
            aria-pressed={rating === r}
            className={cx("rounded border px-2 py-0.5", rating === r ? "border-brand-500 bg-brand-50 text-brand-700" : "border-slate-300 hover:bg-slate-50")}
          >
            {r === 1 ? "Yes" : "No"}
          </button>
        ))}
        {state === "error" && <span className="text-brand-700">Could not save, try again.</span>}
      </div>
      {state === "asking" && (
        <form
          className="mt-2 flex gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            send(-1, comment.trim());
          }}
        >
          <input
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="What should be better? (optional; never shown to clients)"
            aria-label="What should be better?"
            className="flex-1 rounded-md border border-slate-300 px-2 py-1 text-xs outline-none focus:border-brand-500"
          />
          <button type="submit" className="rounded-md bg-slate-800 px-2.5 py-1 text-white">Send</button>
        </form>
      )}
    </div>
  );
}
