import { useState } from "react";
import { useSearchParams } from "react-router";
import type { Wish } from "../../api/client";
import { moveMonth, readDay, today } from "../../lib/dates";

export const PERIODS = [
  { value: "month", label: "This month" },
  { value: "last-month", label: "Last month" },
  { value: "quarter", label: "This quarter" },
  { value: "last-quarter", label: "Last quarter" },
  { value: "year", label: "This year" },
  { value: "last-year", label: "Last year" },
  { value: "12-months", label: "Last 12 months" },
  { value: "5-years", label: "Last 5 years" },
  { value: "all", label: "Everything" },
  { value: "custom", label: "Other dates" },
] as const;
export type Period = (typeof PERIODS)[number]["value"];
const USUAL = "12-months";

/** What a period is compared with. For a period that is not over yet, the server takes the same days of the one before. */
export function comparisonsOf(period: Period) {
  const before = period === "month" || period === "last-month" ? "month before"
    : period === "quarter" || period === "last-quarter" ? "quarter before"
      : period === "year" || period === "last-year" ? "year before" : "time before";
  return [
    { value: "", label: "No comparison" }, { value: "before", label: `With the ${before}` },
    { value: "year", label: "With the same period last year" }, { value: "custom", label: "With other dates" },
  ];
}

const firstOf = (day: string) => `${day.slice(0, 8)}01`;
const lastOf = (day: string) => moveMonth(`${day.slice(0, 4)}-01-31`, Number.parseInt(day.slice(5, 7), 10) - 1);

/** The days of a period. The present month, quarter or year ends today, because the rest has not happened yet. */
export function daysOf(period: Exclude<Period, "custom">, now: string): { from: string | null; to: string } {
  const month = firstOf(now);
  const quarter = moveMonth(month, -((Number.parseInt(now.slice(5, 7), 10) - 1) % 3));
  const year = `${now.slice(0, 4)}-01-01`;
  switch (period) {
    case "month":
      return { from: month, to: now };
    case "last-month":
      return { from: moveMonth(month, -1), to: lastOf(moveMonth(month, -1)) };
    case "quarter":
      return { from: quarter, to: now };
    case "last-quarter":
      return { from: moveMonth(quarter, -3), to: lastOf(moveMonth(quarter, -1)) };
    case "year":
      return { from: year, to: now };
    case "last-year":
      return { from: moveMonth(year, -12), to: moveMonth(`${now.slice(0, 4)}-12-31`, -12) };
    case "12-months":
      return { from: moveMonth(month, -11), to: now };
    case "5-years":
      return { from: moveMonth(year, -48), to: now };
    case "all":
      return { from: null, to: now };
  }
}

const numbers = (text: string | null) => (text !== null && /^\d+(,\d+)*$/.test(text) ? text.split(",").map((one) => Number.parseInt(one, 10)) : null);
const oneOf = <Known extends string>(text: string | null, known: readonly Known[]) => known.find((one) => one === text) ?? null;
const periodOf = (text: string | null): Period => PERIODS.find(({ value }) => value === text)?.value ?? USUAL;
const day = (text: string | null) => (text !== null && /^\d{4}-\d\d-\d\d$/.test(text) ? readDay(`${text.slice(8)}/${text.slice(5, 7)}/${text.slice(0, 4)}`) : null);

/** What the user has chosen for all reports. It is in the address, so it stays on the way to another report and back. */
export function useChoices() {
  const [params, setParams] = useSearchParams();
  const [search, setSearch] = useState("");
  const now = today();
  const period = periodOf(params.get("period"));
  const usual = daysOf(period === "custom" ? "12-months" : period, now);
  const from = period === "custom" ? day(params.get("from")) ?? usual.from : usual.from;
  const to = period === "custom" ? day(params.get("to")) ?? usual.to : usual.to;
  const compare = oneOf(params.get("compare"), ["before", "year", "custom"]);
  const before = daysOf("last-month", from ?? to);
  const wish: Wish = {
    date_from: from, date_to: to,
    step: oneOf(params.get("step"), ["month", "quarter", "year"]),
    accounts: numbers(params.get("accounts")), categories: numbers(params.get("categories")),
    currency: /^[A-Z]{3}$/.exec(params.get("currency") ?? "")?.[0] ?? null,
    compare,
    ...(compare === "custom" && { compare_from: day(params.get("other-from")) ?? before.from, compare_to: day(params.get("other-to")) ?? before.to }),
    ...(search.trim() !== "" && { search: search.trim() }),
  };
  return {
    period, wish, address: params.size === 0 ? "" : `?${params.toString()}`,
    /** The name that is looked for. It is not in the address, because browsers keep a history of those. */
    search, setSearch,
    /** Nothing takes a choice away. */
    choose: (changes: Readonly<Record<string, string | null>>) => {
      const next = new URLSearchParams(params);
      for (const [name, value] of Object.entries(changes)) {
        if (value === null || value === "") next.delete(name);
        else next.set(name, value);
      }
      setParams(next, { replace: true });
    },
  };
}

export type Choices = ReturnType<typeof useChoices>;
