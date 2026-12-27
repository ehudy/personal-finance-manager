import { useSuspenseQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import type { Account, Category } from "../../api/client";
import { accountsQuery, categoriesQuery } from "../../api/queries";
import { byName, comparable, fit, SAME } from "../../lib/sort";

/** What the money of an entry was for or where it went: a category, or another account. */
export interface Side {
  category_id: number | null;
  account_id: number | null;
  /** Neither of both: the entry balances the difference of a statement. */
  is_adjustment?: boolean;
}

/** Instead of a category. It cannot be chosen, because only a reconciliation makes such an entry. */
export const ADJUSTMENT = "Reconciliation adjustment";

/** A side that can be chosen. Accounts are written in brackets, as in Quicken: [Bank B]. */
export interface Choice extends Side {
  text: string;
  plain: string;
  /** Of an account in another currency than the entry. */
  currency: string | null;
}

export interface Sides {
  choices: readonly Choice[];
  /** How a side is written. */
  name: (side: Side) => string;
}

export const inBrackets = (name: string) => `[${name}]`;
export const isInBrackets = (text: string) => text.startsWith("[");
export const withoutBrackets = (text: string) => (isInBrackets(text) ? text.slice(1).replace(/\]$/, "") : "");

function build(
  categories: readonly Category[], accounts: readonly Account[],
  offersCategory: (category: Category) => boolean, offersAccount: (account: Account) => boolean, own: string | null,
): Sides {
  const mainOf = new Map(categories.filter(({ parent_id }) => parent_id === null).map((one) => [one.id, one]));
  const categoryNames = new Map<number, string>();
  const offered: { id: number; name: string }[] = [];
  for (const category of categories) {
    const { id, name, parent_id } = category;
    const main = parent_id === null ? undefined : mainOf.get(parent_id);
    const full = main ? `${main.name}: ${name}` : name;
    categoryNames.set(id, full);
    if (offersCategory(category) && (main === undefined || offersCategory(main))) offered.push({ id, name: full });
  }
  const accountNames = new Map(accounts.map(({ id, name }) => [id, inBrackets(name)]));
  return {
    choices: [
      ...offered.sort(byName).map(({ id, name }) => ({
        category_id: id, account_id: null, text: name, plain: comparable(name), currency: null,
      })),
      ...accounts.filter(offersAccount).sort(byName).map(({ id, name, currency_code }) => ({
        category_id: null, account_id: id, text: inBrackets(name), plain: comparable(name),
        currency: own === null || currency_code === own ? null : currency_code,
      })),
    ],
    name: ({ category_id, account_id, is_adjustment = false }) =>
      is_adjustment ? ADJUSTMENT : (category_id !== null ? categoryNames.get(category_id) : accountNames.get(account_id ?? 0)) ?? "",
  };
}

/**
 * All names, and what can be chosen for an entry of the given account. That is every active category, and every
 * account to which it can transfer money, unless it is archived.
 */
export const sidesOf = (own: Account | null, categories: readonly Category[], accounts: readonly Account[]): Sides =>
  build(
    categories, accounts, ({ is_active }) => is_active,
    ({ id, is_archived }) => own !== null && id !== own.id && !is_archived, own?.currency_code ?? null,
  );

/** Also what is not used any more, because older entries can still be found by it. */
export const allSides = (categories: readonly Category[], accounts: readonly Account[]): Sides =>
  build(categories, accounts, () => true, () => true, null);

/** Only active categories of one kind, for example for the interest of an investment. */
export const categorySides = (categories: readonly Category[], kind: Category["kind"]): Sides =>
  build(categories, [], (one) => one.is_active && one.kind === kind, () => false, null);

export function useSides(own: Account | null): Sides {
  const { data: categories } = useSuspenseQuery(categoriesQuery);
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  return useMemo(() => sidesOf(own, categories, accounts), [own, categories, accounts]);
}

/** The same for any account, by its number. */
export function useSidesFor(): (accountId: number) => Sides {
  const { data: categories } = useSuspenseQuery(categoriesQuery);
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  return (accountId) => sidesOf(accounts.find(({ id }) => id === accountId) ?? null, categories, accounts);
}

/** Text in brackets means only accounts. */
const possible = ({ choices }: Sides, text: string) =>
  isInBrackets(text) ? choices.filter(({ account_id }) => account_id !== null) : choices;

/**
 * What fits to the typed text, the best first. Categories that were used before with the same payee come before
 * others that fit equally well.
 */
export function suggestSides(sides: Sides, text: string, usedBefore: readonly number[] = []): Choice[] {
  const typed = comparable(text);
  const place = ({ category_id }: Choice) => {
    const index = usedBefore.indexOf(category_id ?? 0);
    return index === -1 ? usedBefore.length : index;
  };
  return possible(sides, text)
    .map((choice) => ({ choice, quality: fit(choice.plain, typed) }))
    .filter(({ quality }) => quality !== null)
    .sort((one, other) => (one.quality ?? 0) - (other.quality ?? 0) || place(one.choice) - place(other.choice))
    .map(({ choice }) => choice);
}

/** What the user means with a text that was not chosen from the list, but typed or pasted completely. */
export function findSide(sides: Sides, text: string): Choice | null {
  const typed = comparable(text);
  if (typed === "") return null;
  const [first] = suggestSides(sides, text);
  if (first && fit(first.plain, typed) === SAME) return first;
  // "Groceries" is enough for "Food: Groceries" if there is only one.
  const [only, another] = possible(sides, text).filter((one) => comparable(one.text.split(": ").at(-1) ?? "") === typed);
  return only && !another ? only : null;
}
