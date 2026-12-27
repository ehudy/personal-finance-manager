import type { Account } from "../../api/client";
import { formatDay } from "../../lib/dates";

/** Whether the value of the account is stated by the user, as for a pension fund. */
export const isValuedByHand = ({ value_state }: Account) => value_state !== null;

/** Why the value of an account is only an estimate today, or null. */
export function doubtAbout({ value_state, valued_on, is_at_cost, has_old_price }: Account): string | null {
  if (is_at_cost) return "Estimated: there is no price for some of the securities. They count with their cost.";
  if (has_old_price) return "Estimated: the price of a security is an old one. The page Investments shows its date.";
  if (value_state === "none") return "Estimated: no value was stated yet. This is only what was paid in.";
  if (value_state === "old") return `Estimated: the value was last stated on ${formatDay(valued_on ?? "")}.`;
  return null;
}
