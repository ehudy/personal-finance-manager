import { useQuery, useQueryClient, useSuspenseQuery } from "@tanstack/react-query";
import { type KeyboardEvent, useMemo, useRef } from "react";
import { flushSync } from "react-dom";
import {
  type Account, ApiProblem, type EntryText, type LineText, type Payee, type RateDetails, type Row,
} from "../../api/client";
import {
  accountsQuery, categoriesQuery, currenciesQuery, payeesQuery, preferencesQuery, rememberedQuery,
} from "../../api/queries";
import { dateAfterKey } from "../../components/DateInput";
import { fillingIn } from "../../components/inputs";
import { useDraft } from "./drafts";
import {
  copyOf, type Filled, fillIn, isEmpty, isSame, type Mistakes, newEntry, type Place, placeOf, readEntry, textOf, toText, withAmount, withLine,
} from "./entry";
import { type KnownPayee, payeeNamed, prepare } from "./payees";
import { draftOf, type Typed } from "./save";
import { type Sides, sidesOf, useSides } from "./sides";

/** One entry while it is typed, either in a row or in the window with all details. */
export interface EntryState extends Typed {
  /** Its text at the beginning. Null for a draft, which always counts as changed. */
  start: EntryText | null;
  /** The payee at the beginning. */
  payee?: { id: number | null; name: string | null };
  /** The rate that belongs to the entry, as long as it stays on this day. */
  recorded?: { day: string; rate: RateDetails } | null;
  /** What was filled in from an earlier entry, so that another payee can replace it. */
  filled: Filled | null;
  mistakes: Mistakes;
  /** A problem that belongs to no single field. */
  problem: Error | null;
}

const UNTOUCHED = { filled: null, mistakes: {}, problem: null };

export function beginNew(accountId: number, day: string): EntryState {
  const entry = newEntry(day);
  return { id: crypto.randomUUID(), accountId, target: null, entry, start: entry, ...UNTOUCHED };
}

/** The same entry as a new one, on the given day. */
export function beginCopy(row: Row, date: string, sidesFor: (accountId: number) => Sides): EntryState {
  const { accountId, entry } = textOf(row, sidesFor(row.entered_in ?? 0));
  return beginWith({ id: crypto.randomUUID(), accountId, target: null, entry: copyOf(entry, date, sidesFor(accountId)) });
}

/** Continues with a text that is not saved yet, for example a draft. */
export const beginWith = (typed: Typed): EntryState => ({ ...typed, start: null, ...UNTOUCHED });

export function beginChange(row: Row, sides: Sides): EntryState {
  const { accountId, entry } = textOf(row, sides);
  return {
    id: crypto.randomUUID(), accountId, target: { transactionId: row.transaction_id, version: row.version }, entry,
    start: entry, payee: { id: row.payee_id, name: row.payee },
    recorded: row.recorded_rate && { day: row.date, rate: row.recorded_rate }, ...UNTOUCHED,
  };
}

/** A key can already change the date, such as + for the next day. Then it is not also written into the field. */
export function withDateKey(state: EntryState, key: KeyboardEvent): EntryState {
  const day = dateAfterKey(state.entry.date, key);
  if (day === null) return state;
  key.preventDefault();
  return { ...state, entry: { ...state.entry, date: day } };
}

export function isChanged({ target, entry, start }: EntryState): boolean {
  if (start === null) return true;
  return target === null && isEmpty(start) ? !isEmpty(entry) : !isSame(entry, start);
}

/** Shows a problem that the server has found, if possible at the field that has to be corrected. */
export function refused(state: EntryState, problem: Error): EntryState {
  const place = problem instanceof ApiProblem ? placeOf(problem.field, state.entry) : null;
  if (place === null) return { ...state, mistakes: {}, problem };
  return { ...state, mistakes: { [place]: sentence(problem) }, problem: null };
}

/** What a problem says, in one line. */
export const sentence = (problem: Error) =>
  problem instanceof ApiProblem ? `${problem.message} ${problem.advice}`.trim() : problem.message;

const NEVER: number[] = [];

/**
 * What can be done with the typed entry. While it is typed, it is kept as a draft, unless something else takes care
 * of that, such as the window that was opened for it.
 */
export function useEntry(state: EntryState, setState: (update: (old: EntryState) => EntryState) => void, isPaused = false) {
  const client = useQueryClient();
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const { data: payees } = useSuspenseQuery(payeesQuery);
  const { data: { base_currency: base } } = useSuspenseQuery(preferencesQuery);
  const { data: currencies } = useSuspenseQuery(currenciesQuery); // here, so that the window always opens at once
  const account = accounts.find(({ id }) => id === state.accountId) ?? null;
  const sides = useSides(account);
  const known = prepare(payees);
  const { entry, id, target } = state;
  const hasChanged = isChanged(state);

  const { accountId } = state;
  const fields = useMemo(
    () => (hasChanged ? draftOf({ id, accountId, target, entry }) : null),
    [hasChanged, id, accountId, target, entry],
  );
  useDraft(client, id, fields, isPaused);
  const filling = useRef<Promise<unknown>>(Promise.resolve());

  const payee = entry.payee.trim() === "" ? null : payeeNamed(known, entry.payee);
  const { data: remembered } = useQuery({
    ...rememberedQuery(accountId, payee?.id ?? 0), enabled: payee !== null,
  });

  const read = (text: EntryText, own: Account) => readEntry(text, { account: own, accounts, sides, base, payee: state.payee });

  /** Another text. A mistake disappears when it is corrected, but none appears while the user is still typing. */
  function withText(old: EntryState, text: EntryText, place?: Place): EntryState {
    const result = Object.keys(old.mistakes).length > 0 && account ? read(text, account) : null;
    const still = result && "mistakes" in result ? result.mistakes : {};
    const mistakes = Object.entries(old.mistakes).filter(([one]) => one !== place && one in still);
    return { ...old, entry: text, mistakes: Object.fromEntries(mistakes), problem: null };
  }
  function change(place: Place, update: (entry: EntryText) => EntryText) {
    setState((old) => withText(old, update(old.entry), place));
  }

  return {
    account,
    accounts,
    sides,
    base,
    currencies,
    known,
    hasChanged,
    /** The categories that were used before with this payee. */
    usedBefore: remembered?.category_ids ?? NEVER,
    /** The entry belongs to another account. */
    setAccount: (accountId: number) => {
      const currency = accounts.find(({ id }) => id === accountId)?.currency_code;
      setState((old) => ({
        ...old, accountId, mistakes: {}, problem: null,
        ...(currency !== account?.currency_code && { entry: { ...old.entry, rate: "" } }), // it was for the other one
      }));
    },
    setText: (
      place: "date" | "reference" | "payee" | "comment" | "original_currency" | "original_amount" | "rate", text: string,
    ) => {
      change(place, (old) => ({ ...old, [place]: text }));
    },
    setAmount: (field: "outgoing" | "incoming", text: string) => {
      setState((old) => ({
        ...withText(old, withAmount(old.entry, field, text), "amount"),
        filled: old.filled && { ...old.filled, amount: null }, // from now on, it is the user's own amount
      }));
    },
    setLine: (index: number, changes: Partial<LineText>) => {
      const field = "amount" in changes ? "amount" : "other_amount" in changes ? "other_amount" : "side";
      change(`${field}.${index}`, (old) => withLine(old, index, changes));
    },
    setLines: (lines: LineText[]) => {
      change("lines", (old) => ({ ...old, lines }));
    },
    /** Puts a category into a line that was created a moment ago. */
    chooseCreated: (index: number, id: number) => {
      const now = sidesOf(account, client.getQueryData(categoriesQuery.queryKey) ?? [], accounts);
      const side = toText({ category_id: id, account_id: null }, now);
      change(`side.${index}`, (old) => withLine(old, index, side));
    },
    /** The last entry with the payee is probably like the new one. The user can still change everything. */
    choosePayee: ({ id: payeeId, name }: Payee) => {
      change("payee", (old) => ({ ...old, payee: name }));
      if (target !== null) return;
      filling.current = client.query(rememberedQuery(accountId, payeeId)).then((last) => {
        fillingIn(() => {
          flushSync(() => { // the user could already be in one of these fields, or about to open the window
            setState((old) => {
              if (old.id !== id || old.entry.payee !== name) return old;
              const { entry: next, filled } = fillIn(old.entry, old.filled, last, sides);
              return { ...withText(old, next), filled };
            });
          });
        });
      }, () => undefined); // without it, the user types everything
    },
    /** Waits until everything is there that the payee brings. */
    whenFilled: () => filling.current,
    prepareFor: ({ id: payeeId }: Payee) => {
      client.query(rememberedQuery(accountId, payeeId)).catch(() => null);
    },
    /** What the server expects, or what is wrong. Mistakes are also shown. */
    read: (): ReturnType<typeof readEntry> => {
      if (account === null) return { mistakes: {} };
      const result = read(entry, account);
      if ("mistakes" in result) setState((old) => ({ ...old, mistakes: result.mistakes, problem: null }));
      return result;
    },
  };
}

export type EntryEditor = ReturnType<typeof useEntry>;
export type { KnownPayee };
