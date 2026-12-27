import { ApiProblem } from "../api/client";
import { cn } from "../lib/cn";

/** Explains what went wrong and what to do about it. */
export function ProblemBox({ problem, className }: { problem: Error; className?: string }) {
  const known = problem instanceof ApiProblem ? problem : null;
  return (
    <div role="alert" className={cn("rounded-md border border-red-200 bg-red-50 px-3 py-2 text-red-900", className)}>
      <p className="font-medium">{known ? known.message : "Something went wrong."}</p>
      {known && known.details.length > 0 && (
        <ul className="my-1 max-h-48 list-disc overflow-y-auto pl-5">
          {known.details.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
      {known?.advice && <p>{known.advice}</p>}
    </div>
  );
}
