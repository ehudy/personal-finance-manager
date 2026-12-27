import { cn } from "../lib/cn";

/** A few ways to see the same thing. Exactly one of them is chosen. */
export function Segments({ label, options, chosen, onChoose }: {
  label: string; options: readonly string[]; chosen: string; onChoose: (option: string) => void;
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex flex-wrap rounded-md border border-slate-300 p-0.5">
      {options.map((option) => (
        <button
          key={option}
          type="button"
          aria-pressed={option === chosen}
          className={cn("rounded px-2.5 py-0.5", option === chosen ? "bg-accent font-medium text-white" : "text-slate-700 hover:bg-slate-100")}
          onClick={() => { onChoose(option); }}
        >
          {option}
        </button>
      ))}
    </div>
  );
}
