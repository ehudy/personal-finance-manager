import { TriangleAlert } from "lucide-react";
import type { BudgetPeriod } from "../../api/client";
import { cn } from "../../lib/cn";

const BAR = { ok: "bg-emerald-600", near: "bg-amber-500", over: "bg-red-600" };
const WORDS = { ok: "", near: "Nearly used up", over: "More than planned" };

/** How much of a budget is used: as a bar, as a number, and if it matters also as a sign with words. */
export function Used({ period: { percent, state } }: { period: BudgetPeriod }) {
  if (percent === null && state === "ok") return null;
  return (
    <span className="flex items-center gap-2">
      <span aria-hidden="true" className="h-2 w-16 shrink-0 overflow-hidden rounded-full bg-slate-200">
        <span className={cn("block h-full rounded-full", BAR[state])} style={{ width: `${Math.min(100, percent ?? 100)}%` }} />
      </span>
      <span className="tabular-nums">{percent === null ? "" : `${percent}%`}</span>
      {state !== "ok" && (
        <span title={WORDS[state]} className={state === "over" ? "text-red-700" : "text-amber-700"}>
          <TriangleAlert role="img" aria-label={WORDS[state]} className="size-4" />
        </span>
      )}
    </span>
  );
}
