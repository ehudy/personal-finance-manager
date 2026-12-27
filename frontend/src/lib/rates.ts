import type { RateDetails } from "../api/client";
import { formatDay } from "./dates";

/**
 * Exchange rates, as text and without ever using a JavaScript number. Two currencies always have the same order, as
 * banks quote them: 1 USD = 3.65 ILS. It is the opposite of the order in which the server lists the currencies.
 */

export type Pair = readonly [from: string, to: string];

export const pairOf = (one: string, other: string, order: readonly string[]): Pair =>
  order.indexOf(one) > order.indexOf(other) ? [one, other] : [other, one];

export function readRate(typed: string): { rate: string } | { problem: string } {
  const text = typed.replace(/[\s\u200e\u200f\u202a-\u202e\u2066-\u2069]/g, "");
  if (!/^(\d{1,5}(\.\d{0,10})?|\.\d{1,10})$/.test(text) || !/[1-9]/.test(text)) {
    return { problem: "Type a rate such as 3.6512, with a point before the decimals." };
  }
  const [whole = "", decimals = ""] = text.split(".");
  return { rate: `${whole.padStart(1, "0")}.${decimals.padEnd(1, "0")}` };
}

const PLACES = 6; // of a rate that is only shown
const UNIT = 10n ** BigInt(PLACES);

function size(amount: string): bigint {
  return BigInt(amount.replace(/[-.]/g, ""));
}

/** What two amounts say about the rate: the price of one unit of the first currency. Null if one of them is zero. */
export function actualRate(from: string, to: string): string | null {
  const [divisor, amount] = [size(from), size(to)];
  if (divisor === 0n || amount === 0n) return null;
  const digits = String((2n * amount * UNIT + divisor) / (2n * divisor)).padStart(PLACES + 1, "0");
  return `${digits.slice(0, -PLACES)}.${digits.slice(-PLACES).replace(/0{1,2}$/, "")}`;
}

const SOURCES: Readonly<Record<string, string>> = {
  typed: "typed for this entry",
  manual: "typed",
  calculated: "calculated from two other rates",
  actual: "from the two amounts",
  bank_of_israel: "Bank of Israel",
};
export const sourceName = (source: string) => SOURCES[source] ?? source;

/** Where a rate comes from: "Bank of Israel, 23/12/2026" */
export const originOf = ({ source, date }: Pick<RateDetails, "source" | "date">) =>
  date === null ? sourceName(source) : `${sourceName(source)}, ${formatDay(date)}`;

export const equation = ([from, to]: Pair, rate: string) => `1 ${from} = ${rate} ${to}`;

/** Everything about a rate, in one line. */
export const describeRate = (rate: RateDetails) =>
  `${equation([rate.from_currency, rate.to_currency], rate.rate)} (${originOf(rate)})`;

/** The rate that the user typed for one entry. Any other one was found, and has to be found again for another day. */
export const typedRate = (rate: RateDetails | null) => (rate?.source === "typed" ? rate.rate : null);
