import type { Occurrence, Schedule } from "../../api/client";
import { daysBetween, formatDay } from "../../lib/dates";
import type { Sides } from "../register/sides";

type Unit = Schedule["unit"];

/** The usual ones. Every other rhythm is "custom". */
export const FREQUENCIES = [
  { value: "day-1", label: "Daily" },
  { value: "week-1", label: "Weekly" },
  { value: "week-2", label: "Every 2 weeks" },
  { value: "month-1", label: "Monthly" },
  { value: "month-2", label: "Every 2 months" },
  { value: "month-3", label: "Quarterly" },
  { value: "month-6", label: "Every 6 months" },
  { value: "year-1", label: "Yearly" },
] as const;
export const UNITS: readonly { value: Unit; label: string }[] = [
  { value: "day", label: "days" }, { value: "week", label: "weeks" }, { value: "month", label: "months" }, { value: "year", label: "years" },
];

export function describeRhythm({ unit, interval }: Pick<Schedule, "unit" | "interval">): string {
  const usual = FREQUENCIES.find(({ value }) => value === `${unit}-${interval}`);
  return usual?.label ?? `Every ${interval} ${UNITS.find(({ value }) => value === unit)?.label ?? ""}`;
}

/** A category, an account, or how many of them. */
export function describeSides({ lines }: Pick<Schedule, "lines">, sides: Sides): string {
  const [only, another] = lines;
  return only && !another ? sides.name(only) : `Split, ${lines.length} lines`;
}

/** What the user calls it. */
export const nameOf = (schedule: Schedule, sides: Sides): string => schedule.payee ?? describeSides(schedule, sides);

/** "today", "tomorrow", "in 5 days", and "3 days ago" for what waits. */
export function describeDistance(day: string, today: string): string {
  const days = daysBetween(today, day);
  if (days === 0) return "today";
  if (days === 1) return "tomorrow";
  if (days === -1) return "yesterday";
  return days > 0 ? `in ${days} days` : `${-days} days ago`;
}

/** A single date can have another day than planned. */
export const describeDay = ({ date, due_date }: Occurrence) =>
  date === due_date ? formatDay(date) : `${formatDay(date)}, instead of ${formatDay(due_date)}`;
