import type { Payee } from "../../api/client";
import { byName, matches } from "../../lib/sort";

/** After many years there are thousands of payees. Showing them all at once would be slow, and nobody reads them. */
export const MOST_SHOWN = 200;

/** The payees with this text in their name or in one of their other names. */
export function findPayees(payees: readonly Payee[], search: string): { shown: Payee[]; count: number } {
  const found = payees
    .filter(({ name, aliases }) => [name, ...aliases.map((alias) => alias.name)].some((one) => matches(one, search)))
    .sort(byName);
  return { shown: found.slice(0, MOST_SHOWN), count: found.length };
}
