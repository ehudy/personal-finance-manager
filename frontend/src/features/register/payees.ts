import type { Payee } from "../../api/client";
import { BEGINS, byName, comparable, fit } from "../../lib/sort";

/** A payee with all its names, prepared for comparing. */
export interface KnownPayee {
  payee: Payee;
  names: readonly { name: string; plain: string }[];
}

const prepared = new WeakMap<readonly Payee[], readonly KnownPayee[]>();

/** After many years there are thousands of payees, so each list from the server is prepared only once. */
export function prepare(payees: readonly Payee[]): readonly KnownPayee[] {
  const known = prepared.get(payees) ?? payees.map((payee) => ({
    payee,
    names: [payee, ...payee.aliases].map(({ name }) => ({ name, plain: comparable(name) })),
  }));
  prepared.set(payees, known);
  return known;
}

export interface FoundPayee {
  payee: Payee;
  /** The other name by which it was found. */
  alias: string | undefined;
  /** Whether it begins with what was typed. Others are only offered, because a new payee could be meant. */
  begins: boolean;
}

/** The payees that fit to the typed text, the best and then the latest first. Inactive ones only on request. */
export function suggestPayees(known: readonly KnownPayee[], text: string, withInactive = false): FoundPayee[] {
  const typed = comparable(text);
  return known
    .filter(({ payee }) => payee.is_active || withInactive)
    .flatMap(({ payee, names }) => {
      const found = names
        .flatMap(({ name, plain }) => {
          const quality = fit(plain, typed);
          return quality === null ? [] : [{ name, quality }];
        })
        .sort((one, other) => one.quality - other.quality)[0];
      return found ? [{ payee, ...found }] : [];
    })
    .sort(
      (one, other) =>
        one.quality - other.quality ||
        (other.payee.last_used ?? "").localeCompare(one.payee.last_used ?? "") ||
        byName(one.payee, other.payee),
    )
    .map(({ payee, name, quality }) => ({
      payee, alias: name === payee.name ? undefined : name, begins: typed !== "" && quality <= BEGINS,
    }));
}

/** The payee that is meant with a complete name, also with one of its other names. The server decides like this too. */
export function payeeNamed(known: readonly KnownPayee[], text: string): Payee | null {
  const typed = comparable(text);
  return known.find(({ names }) => names.some(({ plain }) => plain === typed))?.payee ?? null;
}
