import type { Suggestion, Suggestions } from "../../components/Suggest";
import type { Account } from "../../api/client";
import { quoted } from "../../lib/names";
import { byName, comparable, fit } from "../../lib/sort";
import { toText } from "./entry";
import { payeeNamed, suggestPayees } from "./payees";
import { findSide, inBrackets, isInBrackets, suggestSides, withoutBrackets } from "./sides";
import type { EntryEditor } from "./useEntry";

/** Known payees for a typed text. A name that nobody has yet becomes a new payee when the entry is saved. */
export function payeesFor({ known, choosePayee, prepareFor }: EntryEditor, typed: string): Suggestions {
  const found = suggestPayees(known, typed);
  const name = typed.trim();
  const list: Suggestion[] = found.map(({ payee, alias }) => ({
    key: payee.id,
    text: payee.name,
    note: alias,
    prepare: () => {
      prepareFor(payee);
    },
    choose: () => {
      choosePayee(payee);
    },
  }));
  if (name !== "" && payeeNamed(known, name) === null) {
    list.push({ key: "new", text: `New payee ${quoted(name)}`, choose: () => undefined });
  }
  return { list, isFirstTaken: found[0]?.begins ?? false };
}

/** The accounts to which a new entry can belong, the best fitting name first. */
export function accountsFor({ accounts, account }: EntryEditor, typed: string): Account[] {
  const text = comparable(typed);
  return accounts
    .filter((one) => !one.is_archived || one.id === account?.id)
    .flatMap((one) => {
      const place = text === "" ? 0 : fit(comparable(one.name), text);
      return place === null ? [] : [{ one, place }];
    })
    .sort((a, b) => a.place - b.place || byName(a.one, b.one))
    .map(({ one }) => one);
}

/**
 * Categories and accounts for a line. In a field for accounts only, `asAccount` is true, and the names have no
 * brackets there. `create` opens the window for a new category.
 */
export function sidesFor(
  { sides, usedBefore, setLine }: EntryEditor, index: number, typed: string, asAccount: boolean,
  create: (name: string) => void,
): Suggestions {
  const text = asAccount ? inBrackets(typed) : typed;
  const found = suggestSides(sides, text, usedBefore);
  const list: Suggestion[] = found.map((choice) => ({
    key: choice.text,
    text: asAccount ? withoutBrackets(choice.text) : choice.text,
    note: choice.currency ?? undefined,
    choose: () => {
      setLine(index, toText(choice, sides));
    },
  }));
  const name = typed.trim();
  if (name !== "" && !isInBrackets(text) && findSide(sides, text) === null) {
    list.push({
      key: "new",
      text: `New category ${quoted(name)} ...`,
      isCommand: true,
      choose: () => {
        create(name);
      },
    });
  }
  return { list, isFirstTaken: comparable(typed) !== "" }; // an emptied field stays empty
}
