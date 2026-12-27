import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight, type LucideIcon } from "lucide-react";
import { cn } from "../lib/cn";
import { daysOfMonth, MONTHS, moveMonth, spokenDay, today, WEEKDAYS } from "../lib/dates";

function Step({ label, icon: Icon, onClick }: { label: string; icon: LucideIcon; onClick: () => void }) {
  return (
    <button
      type="button"
      tabIndex={-1}
      title={label}
      aria-label={label}
      className="flex size-7 items-center justify-center rounded text-slate-600 hover:bg-slate-100 hover:text-slate-900"
      onClick={onClick}
    >
      <Icon aria-hidden="true" className="size-4" />
    </button>
  );
}

interface CalendarProps {
  /** The day that is chosen now, or null. */
  chosen: string | null;
  /** Any day of the month that is shown. */
  month: string;
  onMonth: (month: string) => void;
  onChoose: (day: string) => void;
}

/** One month, to choose a day with the mouse. The keyboard stays in the date field, which has keys of its own. */
export function Calendar({ chosen, month, onMonth, onChoose }: CalendarProps) {
  const now = today();
  const step = (months: number) => () => { onMonth(moveMonth(month, months)); };
  return (
    <div className="w-60 p-1 text-sm select-none">
      <div className="mb-1 flex items-center">
        <Step label="One year back" icon={ChevronsLeft} onClick={step(-12)} />
        <Step label="One month back" icon={ChevronLeft} onClick={step(-1)} />
        <p className="flex-1 text-center font-semibold">
          {MONTHS[Number.parseInt(month.slice(5, 7), 10) - 1]} {month.slice(0, 4)}
        </p>
        <Step label="One month on" icon={ChevronRight} onClick={step(1)} />
        <Step label="One year on" icon={ChevronsRight} onClick={step(12)} />
      </div>
      <div className="grid grid-cols-7 text-center">
        {WEEKDAYS.map((name) => (
          <span key={name} aria-hidden="true" className="py-1 text-xs font-medium text-slate-500">
            {name.slice(0, 2)}
          </span>
        ))}
        {daysOfMonth(month).map((day) => (
          <button
            key={day}
            type="button"
            tabIndex={-1}
            aria-label={spokenDay(day)}
            aria-pressed={day === chosen}
            className={cn(
              "h-7 rounded tabular-nums hover:bg-slate-100",
              day.slice(0, 7) !== month.slice(0, 7) && "text-slate-500",
              day === now && "font-semibold text-accent",
              day === chosen && "bg-accent text-white hover:bg-accent",
            )}
            onClick={() => { onChoose(day); }}
          >
            {Number.parseInt(day.slice(8), 10)}
          </button>
        ))}
      </div>
      <button
        type="button"
        tabIndex={-1}
        className="mt-1 h-7 w-full rounded border-t border-slate-200 font-medium text-accent hover:bg-slate-100"
        onClick={() => { onChoose(now); }}
      >
        Today
      </button>
    </div>
  );
}
