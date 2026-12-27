import type { Account, EntryFields, EntryText, LineText, Remembered, Row } from "../../api/client";
import { formatDay, readDay } from "../../lib/dates";
import { add, formatMoney, isNegative, isZero, negate, readMoney, type Reading } from "../../lib/money";
import { quoted } from "../../lib/names";
import { readRate, typedRate } from "../../lib/rates";
import type { ColumnId } from "./columns";
import { ADJUSTMENT, findSide, type Side, type Sides } from "./sides";

/**
 * An entry as it stands in the fields, and what becomes of it.
 *
 * Every amount is seen from one account. It stands in one of two fields: what goes out, or what comes in. The amounts
 * of the lines have the same direction: in a payment of 350.00, a line of 300.00 is a part of the payment. One line
 * can be left without an amount. It gets what remains, so an entry with only one line needs no amount there.
 *
 * A transfer to an account in another currency has a second amount: what arrives there, or what leaves it. It has the
 * same direction as the first one. The exchange rate follows from both.
 */

export const newLine = (): LineText => ({ text: "", category_id: null, account_id: null, comment: "", amount: "", other_amount: "" });

export const newEntry = (day: string): EntryText => ({
  date: formatDay(day), reference: "", payee: "", comment: "", outgoing: "", incoming: "", original_currency: "", original_amount: "",
  rate: "", lines: [newLine()],
});

const sameLine = (one: LineText, other: LineText | undefined) =>
  other !== undefined &&
  one.text === other.text && one.category_id === other.category_id && one.account_id === other.account_id &&
  one.comment === other.comment && one.amount === other.amount && one.other_amount === other.other_amount;

export function isSame(one: EntryText, other: EntryText): boolean {
  return (
    one.date === other.date && one.reference === other.reference && one.payee === other.payee &&
    one.comment === other.comment && one.outgoing === other.outgoing && one.incoming === other.incoming &&
    one.original_currency === other.original_currency && one.original_amount === other.original_amount &&
    one.rate === other.rate &&
    one.lines.length === other.lines.length && one.lines.every((line, index) => sameLine(line, other.lines[index]))
  );
}

/** Nothing was typed into a new entry. Its date does not count, because it was already there. */
export const isEmpty = (entry: EntryText) => isSame({ ...entry, date: "" }, { ...newEntry(""), date: "" });

export const isSplit = (entry: EntryText) => entry.lines.length > 1;

/** It has an amount in another currency. A row has no field for that, so it is only saved from the window. */
export const hasForeignAmount = (entry: EntryText) =>
  entry.original_amount.trim() !== "" || entry.lines.some(({ other_amount }) => other_amount.trim() !== "");

/** One of the two amounts. Typing into one of them empties the other. */
export function withAmount(entry: EntryText, field: "outgoing" | "incoming", text: string): EntryText {
  const other = field === "outgoing" ? "incoming" : "outgoing";
  return { ...entry, [field]: text, ...(text.trim() !== "" && { [other]: "" }) };
}

/** Puts an amount into the field where it belongs. Nothing comes in: that is shown as 0.00 on that side. */
const inFields = (amount: string) =>
  isNegative(amount)
    ? { outgoing: formatMoney(negate(amount)), incoming: "" }
    : { outgoing: "", incoming: formatMoney(amount) };

export function withLine(entry: EntryText, index: number, changes: Partial<LineText>): EntryText {
  return { ...entry, lines: entry.lines.map((line, at) => (at === index ? { ...line, ...changes } : line)) };
}

const withoutSign = (amount: string) => (isNegative(amount) ? negate(amount) : amount);

export const toText = (side: Side, sides: Sides) => ({
  text: sides.name(side), category_id: side.category_id, account_id: side.account_id,
});

function linesOf(lines: Row["lines"], total: string, sides: Sides): LineText[] {
  const inDirection = (amount: string) => formatMoney(isNegative(total) ? negate(amount) : amount);
  return lines.map((line) => ({
    ...toText(line, sides),
    comment: line.comment ?? "",
    amount: lines.length === 1 ? "" : inDirection(line.amount),
    other_amount: line.other_amount === null ? "" : inDirection(line.other_amount),
  }));
}

/** The line of the entry that this row shows, if the entry belongs to the register of another account. */
export const ownLine = ({ line, lines }: Row) => (line === null ? undefined : lines[line]);

/**
 * Whether the entry can be changed in the row. A transfer can, on both sides. A split can only be changed as a whole,
 * as seen from the account in which it was entered. So can a transfer whose line has its own comment, and everything
 * with a second amount in another currency.
 */
export function fitsInRow(row: Row): boolean {
  const [only, another] = row.lines;
  const isSimple = another === undefined && only?.other_amount === null && row.original_amount === null;
  return isSimple && (ownLine(row)?.comment ?? null) === null;
}

/** The fields of the window with all details in which the keyboard can begin. */
export type Field = "account" | "date" | "reference" | "payee" | "comment" | "outgoing" | "incoming" | "side";

/** The field that belongs to a cell of a register. Null if there is none, or not exactly one, as for a split. */
export function fieldOf({ line, lines }: Row, column: ColumnId): Field | null {
  switch (column) {
    case "date":
    case "reference":
    case "payee":
      return column;
    case "comment":
    case "outgoing":
    case "incoming":
      return line === null ? column : null;
    case "category":
    case "transfer_account":
      return line === null && lines.length === 1 ? "side" : null;
    default:
      return null;
  }
}

type Plan = Pick<Row, "date" | "reference" | "payee" | "comment" | "amount" | "lines">;

/** The text of something that is not an entry yet, as seen from its account. */
export const textOfPlan = ({ date, reference, payee, comment, amount, lines }: Plan, sides: Sides): EntryText => ({
  ...newEntry(date), reference: reference ?? "", payee: payee ?? "", comment: comment ?? "", ...inFields(amount),
  lines: linesOf(lines, amount, sides),
});

/** The text of an existing entry, and the account from which it is seen. */
export function textOf(row: Row, sides: Sides): { accountId: number; entry: EntryText } {
  const other = fitsInRow(row) ? ownLine(row) : undefined;
  const [accountId, amount, lines] =
    other?.account_id == null
      ? [row.entered_in ?? 0, row.total, row.lines]
      : [other.account_id, row.amount, [{ category_id: null, account_id: row.entered_in, is_adjustment: false, amount: "", other_amount: null, comment: null }]];
  return {
    accountId,
    entry: {
      date: formatDay(row.date), reference: row.reference ?? "", payee: row.payee ?? "", comment: row.comment ?? "",
      ...inFields(amount),
      original_currency: row.original_currency ?? "",
      original_amount: row.original_amount === null ? "" : formatMoney(withoutSign(row.original_amount)),
      // Another rate was not typed, but found. If the date is changed, it has to be found again.
      rate: typedRate(row.recorded_rate) ?? "",
      lines: linesOf(lines, amount, sides),
    },
  };
}

/** Where a mistake is. Those with a number belong to one line, `side.0` to the first one, and `lines` to all of them. */
export type Place =
  | "date" | "reference" | "payee" | "comment" | "amount" | "original_currency" | "original_amount" | "rate" | "lines"
  | `side.${number}` | `amount.${number}` | `other_amount.${number}`;
export type Mistakes = Readonly<Partial<Record<Place, string>>>;

/** The amount of the entry. What comes in is positive. */
function readTotal({ outgoing, incoming }: EntryText, currency: string): Reading {
  if (outgoing.trim() !== "" && incoming.trim() !== "") return { problem: "Only one of the two amounts can be used." };
  const reading = readMoney(outgoing.trim() === "" ? incoming : outgoing, currency);
  return "amount" in reading && outgoing.trim() !== "" ? { amount: negate(reading.amount) } : reading;
}

export const isUnused = (line: LineText) => line.text.trim() === "" && line.comment.trim() === "" && line.amount.trim() === "";

export interface Division {
  /** What each line gets, in the direction of the entry, or what is wrong. Null for a line that is not used. */
  parts: readonly (Reading | null)[];
  /** The sum of the lines. */
  sum: string;
  /** What is not divided yet. Null as long as the amount of the entry is unknown. */
  rest: string | null;
}

/** How the amount is divided between the lines. */
export function divide(entry: EntryText, currency: string): Division {
  const total = readTotal(entry, currency);
  const whole = "amount" in total ? (entry.outgoing.trim() === "" ? total.amount : negate(total.amount)) : null;
  const first = Math.max(0, entry.lines.findIndex((line) => !isUnused(line))); // there is always at least one line
  const typed = entry.lines.map((line, index) =>
    index !== first && isUnused(line) ? null : line.amount.trim() === "" ? "rest" : readMoney(line.amount, currency),
  );
  const amounts = typed.flatMap((one) => (one !== null && one !== "rest" && "amount" in one ? [one.amount] : []));
  let sum = add(amounts);
  let rest = whole === null ? null : add([whole, negate(sum)]);
  const isOnly = typed.filter((one) => one !== null).length === 1;
  let isRestGiven = false;
  const parts = typed.map((one): Reading | null => {
    if (one !== "rest") return one;
    if (isRestGiven || rest === null || (isZero(rest) && !isOnly)) return { problem: "Type an amount." };
    const part = rest;
    isRestGiven = true;
    [sum, rest] = [add([sum, part]), "0.00"];
    return { amount: part };
  });
  return { parts, sum, rest };
}

/** A second amount, in another currency. It has the direction of the first one, which is not known yet if it is null. */
function readOther(text: string, currency: string | null, amount: string | null): Reading | null {
  if (currency === null) return null;
  if (text.trim() === "") return { problem: `Enter the amount in ${currency}.` };
  const reading = readMoney(text, currency);
  if ("problem" in reading || amount === null) return reading;
  const isSame = isZero(reading.amount) === isZero(amount) && isNegative(reading.amount) === isNegative(amount);
  return isSame ? reading : { problem: "Both amounts must have the same sign, and only both together can be zero." };
}

function sideOf(line: LineText, sides: Sides): Required<Side> | { problem: string } {
  const isChosen = line.category_id !== null || line.account_id !== null;
  if (!isChosen && line.text === ADJUSTMENT) return { category_id: null, account_id: null, is_adjustment: true };
  const side = isChosen ? line : findSide(sides, line.text);
  if (side !== null) return { category_id: side.category_id, account_id: side.account_id, is_adjustment: false };
  if (line.text.trim() === "") return { problem: "Choose a category, or an account for a transfer." };
  return { problem: `There is no category or account with the name ${quoted(line.text)}.` };
}

/** The currency of the account to which a line transfers money, if it is another one than here. */
export function otherCurrency(
  line: LineText, { account, accounts, sides }: Pick<Context, "account" | "accounts" | "sides">,
): string | null {
  const side = sideOf(line, sides);
  const other = "problem" in side ? undefined : accounts.find(({ id }) => id === side.account_id);
  return other === undefined || other.currency_code === account.currency_code ? null : other.currency_code;
}

/** Whether a rate is needed to know what the entry is worth. An exchange into the base currency already says it. */
export const needsRate = (currency: string, others: readonly (string | null)[], base: string) =>
  currency !== base && !others.includes(base);

interface Context {
  account: Account;
  accounts: readonly Account[];
  sides: Sides;
  base: string;
  /** The payee that the entry had before. If its name was not touched, it stays exactly this one. */
  payee?: { id: number | null; name: string | null } | undefined;
}

/** Turns the text into what the server expects, or explains what is wrong. */
export function readEntry(entry: EntryText, context: Context): { fields: EntryFields } | { mistakes: Mistakes } {
  const { account, accounts, sides, base, payee } = context;
  const mistakes: Partial<Record<Place, string>> = {};
  const day = readDay(entry.date);
  const total = readTotal(entry, account.currency_code);
  const { parts, rest } = divide(entry, account.currency_code);
  const isOutgoing = entry.outgoing.trim() !== "";
  const signed = (amount: string) => (isOutgoing ? negate(amount) : amount);
  const others = entry.lines.map((line, index) => (parts[index] ? otherCurrency(line, context) : null));

  if ("problem" in total) mistakes.amount = total.problem;
  const lines = entry.lines.flatMap((line, index) => {
    const part = parts[index] ?? null;
    if (part === null) return [];
    const side = sideOf(line, sides);
    if ("problem" in side) mistakes[`side.${index}`] = side.problem;
    if ("problem" in part && !("problem" in total)) mistakes[`amount.${index}`] = part.problem;
    const other = readOther(line.other_amount, others[index] ?? null, "amount" in part ? part.amount : null);
    if (other !== null && "problem" in other) mistakes[`other_amount.${index}`] = other.problem;
    if ("problem" in side || "problem" in part || (other !== null && "problem" in other)) return [];
    return [{
      ...side, comment: line.comment, amount: signed(part.amount), other_amount: other && signed(other.amount),
    }];
  });
  if (rest !== null && !isZero(rest) && Object.keys(mistakes).length === 0) {
    mistakes.lines = `The lines do not add up to the amount. ${formatMoney(rest)} remain.`;
  }

  // A field that is not shown does not count: a text can still be there because the account was changed.
  const currency = others.some((other) => other !== null) || entry.original_currency === account.currency_code
    ? "" : entry.original_currency;
  const original = currency === "" ? null
    : readOther(entry.original_amount, currency, "amount" in total ? signed(total.amount) : null);
  if (original !== null && "problem" in original) mistakes.original_amount = original.problem;
  const typed = entry.rate.trim() === "" || !needsRate(account.currency_code, others, base) ? null : readRate(entry.rate);
  if (typed !== null && "problem" in typed) mistakes.rate = typed.problem;

  if (day === null) mistakes.date = "Enter a date as day/month/year, for example 05/01/2026.";
  else {
    const touched = [account.id, ...lines.map(({ account_id }) => account_id)];
    const later = accounts.find(({ id, opening_date }) => touched.includes(id) && opening_date > day);
    if (later) {
      mistakes.date =
        `The account ${quoted(later.name)} begins on ${formatDay(later.opening_date)}. An entry cannot be earlier. ` +
        "If the account is older, correct its opening date first.";
    }
  }
  if (
    day === null || "problem" in total || Object.keys(mistakes).length > 0 ||
    (original !== null && "problem" in original) || (typed !== null && "problem" in typed)
  ) return { mistakes };

  // The comment of an only line would be hidden in the register. It is the comment of the entry.
  const [only, another] = lines;
  const isMoved = only !== undefined && another === undefined && entry.comment.trim() === "";
  const isSamePayee = payee !== undefined && entry.payee === (payee.name ?? "");
  return {
    fields: {
      account_id: account.id,
      date: day,
      reference: entry.reference,
      payee_id: isSamePayee ? payee.id : null,
      payee_name: isSamePayee ? null : entry.payee,
      comment: isMoved ? only.comment : entry.comment,
      amount: total.amount,
      original_currency: original && currency,
      original_amount: original && signed(original.amount),
      rate: typed && typed.rate,
      lines: isMoved ? [{ ...only, comment: null }] : lines,
    },
  };
}

const PLACES = [
  "date", "reference", "payee", "comment", "amount", "original_currency", "original_amount", "rate",
] as const satisfies readonly Place[];

/** The place of a problem that the server has found. */
export function placeOf(field: string | null, entry: EntryText): Place | null {
  if (field === "lines") return isSplit(entry) ? "lines" : "side.0";
  if (field === "payee_name") return "payee";
  return PLACES.find((place) => place === field) ?? null;
}

/** What was filled in from an earlier entry. Null for what the user has typed, which nothing may replace. */
export interface Filled {
  amount: Pick<EntryText, "outgoing" | "incoming"> | null;
  lines: LineText[] | null;
}

/**
 * What the application knows from earlier entries with a payee. It fills only what is empty, or what it has filled
 * in itself for the payee before. What an exchange brought the last time says nothing about the next one.
 */
export function fillIn(
  entry: EntryText, filled: Filled | null, remembered: Remembered, sides: Sides,
): { entry: EntryText; filled: Filled } {
  const { amount, lines } = remembered;
  let next = entry;
  const now: Filled = { amount: null, lines: null };
  const isAmountFree = (one: EntryText) => one.outgoing.trim() === "" && one.incoming.trim() === "";
  if (isAmountFree(entry) || (filled?.amount && entry.outgoing === filled.amount.outgoing && entry.incoming === filled.amount.incoming)) {
    now.amount = amount === null ? { outgoing: "", incoming: "" } : inFields(amount);
    next = { ...next, ...now.amount };
  }
  const isFree = (one: EntryText) => one.lines.every(isUnused);
  if (isFree(entry) || (filled?.lines && isSame({ ...entry, lines: filled.lines }, entry))) {
    const known = linesOf(lines, amount ?? "0.00", sides).map((line) => ({ ...line, other_amount: "" }));
    now.lines = known.length === 0 ? [newLine()] : known;
    next = { ...next, lines: now.lines };
  }
  return { entry: next, filled: now };
}

/** The same entry once more, on another day. A category that is no longer active has to be chosen again. */
export function copyOf(entry: EntryText, date: string, sides: Sides): EntryText {
  const isOffered = (line: LineText) =>
    sides.choices.some(({ category_id, account_id }) => category_id === line.category_id && account_id === line.account_id);
  return {
    ...entry,
    date,
    reference: "",
    rate: "",
    lines: entry.lines.map((line) =>
      isOffered(line) ? line : { ...line, text: "", category_id: null, account_id: null },
    ),
  };
}
