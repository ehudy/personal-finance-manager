import { readDay } from "../../lib/dates";
import { type Reading, readMoney } from "../../lib/money";
import { type KnownPayee, payeeNamed } from "./payees";
import { findSide, type Sides } from "./sides";
import type { Conditions } from "./view";

/** The fields of the filter, as they were typed. */
export interface FilterText {
  from: string;
  to: string;
  payee: string;
  side: string;
  lowest: string;
  highest: string;
  direction: "" | "outgoing" | "incoming";
  /** Only entries whose value in the base currency is unknown. */
  rate: "" | "missing";
  status: "" | "none" | "cleared" | "reconciled";
}

export const NO_FILTER: FilterText = {
  from: "", to: "", payee: "", side: "", lowest: "", highest: "", direction: "", rate: "", status: "",
};

type FilterMistakes = Partial<Record<keyof FilterText, string>>;

/** What the server has to look for. A field that cannot be read is explained, and does not count. */
export function readFilter(
  text: FilterText, known: readonly KnownPayee[], sides: Sides,
): { conditions: Conditions; mistakes: FilterMistakes } {
  const mistakes: FilterMistakes = {};
  function read<Value>(field: keyof FilterText, find: (typed: string) => Value | null, problem: string): Value | null {
    if (text[field].trim() === "") return null;
    const found = find(text[field]);
    if (found === null) mistakes[field] = problem;
    return found;
  }
  const amount = (field: "lowest" | "highest") => {
    const reading: Reading = readMoney(text[field]);
    return read(field, () => ("amount" in reading ? reading.amount : null), "problem" in reading ? reading.problem : "");
  };

  const [from, to] = (["from", "to"] as const).map((field) =>
    read(field, (typed) => readDay(typed), "Enter a date as day/month/year, for example 05/01/2026."),
  );
  const payee = read("payee", (typed) => payeeNamed(known, typed), "There is no payee with this name.");
  const side = read("side", (typed) => findSide(sides, typed), "There is no category or account with this name.");
  const [lowest, highest] = [amount("lowest"), amount("highest")];
  return {
    conditions: {
      ...(from && { date_from: from }),
      ...(to && { date_to: to }),
      ...(payee && { payee_id: payee.id }),
      ...(side?.category_id && { category_id: side.category_id }),
      ...(side?.account_id && { account_id: side.account_id }),
      ...(lowest && { amount_from: lowest }),
      ...(highest && { amount_to: highest }),
      ...(text.direction && { direction: text.direction }),
      ...(text.rate && { rate_is_missing: true }),
      ...(text.status && { clear_status: text.status }),
    },
    mistakes,
  };
}
