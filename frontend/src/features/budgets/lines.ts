import type { BudgetLine, BudgetPeriod, BudgetState, Category, LinesWanted } from "../../api/client";
import { MONTHS } from "../../lib/dates";
import { add } from "../../lib/money";
import { comparable } from "../../lib/sort";

export type Unit = BudgetLine["unit"];
export const UNITS: readonly { value: Unit; label: string; periods: number }[] = [
  { value: "month", label: "Monthly", periods: 12 },
  { value: "quarter", label: "Quarterly", periods: 4 },
  { value: "year", label: "Yearly", periods: 1 },
];
export const unitOf = (unit: Unit) => UNITS.find(({ value }) => value === unit) ?? { value: unit, label: "", periods: 12 };
export const ALL_EXPENSES = "All expenses";

/** The period of a budget that contains a month from 1 to 12. */
export function periodAt({ unit, periods }: Pick<BudgetLine, "unit" | "periods">, month: number): BudgetPeriod | undefined {
  return periods[Math.floor(((month - 1) * unitOf(unit).periods) / 12)];
}

/** "March 2026", "Q1 2026" or "2026". */
export function nameOfPeriod(unit: Unit, { date_from }: BudgetPeriod): string {
  const [year = "", month = "1"] = date_from.split("-");
  const place = Number.parseInt(month, 10) - 1;
  if (unit === "month") return `${MONTHS[place]} ${year}`;
  return unit === "quarter" ? `Q${place / 3 + 1} ${year}` : year;
}

export interface Named<Thing> {
  thing: Thing;
  name: string;
  /** It belongs to the row above. */
  isPart: boolean;
}

/**
 * In the order of the names, and subcategories below their category if that is also in the list. What is for all
 * expenses together comes first.
 */
export function inOrder<Thing extends { category_id: number | null }>(things: readonly Thing[], categories: readonly Category[]): Named<Thing>[] {
  const all = new Map(categories.map((one) => [one.id, one]));
  const listed = new Set(things.map(({ category_id }) => category_id));
  return things
    .map((thing) => {
      const own = all.get(thing.category_id ?? 0);
      const main = all.get(own?.parent_id ?? 0);
      const isPart = main !== undefined && listed.has(main.id);
      const name = own === undefined ? ALL_EXPENSES : main === undefined || isPart ? own.name : `${main.name}: ${own.name}`;
      const order = own === undefined ? "" : `${comparable((main ?? own).name)}\u0001${main ? comparable(own.name) : ""}`;
      return { thing, name, isPart, order };
    })
    .sort((one, other) => one.order.localeCompare(other.order))
    .map(({ thing, name, isPart }) => ({ thing, name, isPart }));
}

/** Budgets that are not a part of another one. Added up, nothing counts twice. */
export function largest(lines: readonly BudgetLine[], categories: readonly Category[]): BudgetLine[] {
  const listed = new Set(lines.map(({ category_id }) => category_id));
  return lines.filter(({ category_id }) => {
    const parent = categories.find(({ id }) => id === category_id)?.parent_id ?? null;
    return category_id !== null && !(parent !== null && listed.has(parent));
  });
}

export const sumOf = <Thing>(things: readonly Thing[], amount: (thing: Thing) => string) => add(things.map(amount));

/** Which entries a sum consists of. */
export const spentIn = (category_id: number | null, { date_from, date_to }: Pick<BudgetPeriod, "date_from" | "date_to">, without: number[] = []): LinesWanted => ({
  kind: "expense", category_id, date_from, date_to, without,
});

export const monthOf = (year: number, month: number) => {
  const two = String(month).padStart(2, "0");
  return { date_from: `${year}-${two}-01`, date_to: new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10) };
};
export const wholeYear = (year: number) => ({ date_from: `${year}-01-01`, date_to: `${year}-12-31` });

/** Subcategories with a budget of their own. What is left of their category does not contain them. */
export const plannedParts = ({ lines }: BudgetState, category: number, categories: readonly Category[]) =>
  categories.filter(({ id, parent_id }) => parent_id === category && lines.some(({ category_id }) => category_id === id)).map(({ id }) => id);
