import { expect, test } from "vitest";
import type { Account, EntryText, LineText, Row } from "../../api/client";
import { account as bank, category, row } from "../../test-tools";
import {
  divide, copyOf, fillIn, fitsInRow, hasForeignAmount, isEmpty, newEntry, newLine, placeOf, readEntry, textOf, withAmount,
} from "./entry";
import { findSide, sidesOf, suggestSides } from "./sides";

const other: Account = { ...bank, id: 2, name: "Bank B", opening_date: "2026-03-01" };
const dollars: Account = { ...bank, id: 3, name: "Dollars", currency_code: "USD" };
const archived: Account = { ...bank, id: 4, name: "Old bank", is_archived: true };
const accounts = [bank, other, dollars, archived];
const categories = [
  category(1, "Food"),
  category(2, "Groceries", { parent_id: 1 }),
  category(3, "Pet food"),
  category(4, "Salary", { kind: "income" }),
  category(5, "Smoking", { is_active: false }),
  category(6, "Pipes", { parent_id: 5 }),
  category(7, "Bank fees"),
];
const sides = sidesOf(bank, categories, accounts);
const typed = (changes: Partial<EntryText>): EntryText => ({ ...newEntry("2026-01-05"), ...changes });
const line = (text: string, amount = "", changes: Partial<LineText> = {}): LineText => ({ ...newLine(), text, amount, ...changes });
const read = (changes: Partial<EntryText>, payee?: { id: number | null; name: string | null }) =>
  readEntry(typed(changes), { account: bank, accounts, sides, base: "ILS", payee });
const texts = (text: string, used: number[] = []) => suggestSides(sides, text, used).map((choice) => choice.text);

test("offers active categories, and accounts to which money can be transferred", () => {
  expect(texts("")).toEqual(["Bank fees", "Food", "Food: Groceries", "Pet food", "Salary", "[Bank B]", "[Dollars]"]);
  expect(texts("[")).toEqual(["[Bank B]", "[Dollars]"]);
  expect(texts("food")).toEqual(["Food", "Food: Groceries", "Pet food"]);
  expect(texts("gro")).toEqual(["Food: Groceries"]);
  expect(texts("BANK")).toEqual(["Bank fees", "[Bank B]"]);
  expect(texts("ood")).toEqual(["Food", "Food: Groceries", "Pet food"]);
  expect(texts("smoking")).toEqual([]);
});

test("categories that were used before come first among those that fit equally well", () => {
  expect(texts("", [4, 2]).slice(0, 3)).toEqual(["Salary", "Food: Groceries", "Bank fees"]);
  expect(texts("food", [2, 3])).toEqual(["Food", "Food: Groceries", "Pet food"]);
});

test.each([
  ["food", "Food"],
  ["Food: groceries", "Food: Groceries"],
  ["groceries", "Food: Groceries"],
  ["bank b", "[Bank B]"],
  ["[Bank B]", "[Bank B]"],
  ["[Food]", undefined],
  ["Foo", undefined],
  ["", undefined],
  ["Pipes", undefined],
])("the text %j means %j", (text, expected) => {
  expect(findSide(sides, text)?.text).toBe(expected);
});

test("a simple entry takes the whole amount for its category", () => {
  expect(read({ reference: "1041", payee: "Corner Shop", comment: "Bread", outgoing: "54.9", lines: [line("groceries")] })).toEqual({
    fields: {
      account_id: 1, date: "2026-01-05", reference: "1041", payee_id: null, payee_name: "Corner Shop", comment: "Bread",
      amount: "-54.90", original_currency: null, original_amount: null, rate: null,
      lines: [{ category_id: 2, account_id: null, is_adjustment: false, amount: "-54.90", other_amount: null, comment: "" }],
    },
  });
  expect(read({ incoming: "54.9", lines: [line("Food")] })).toMatchObject({
    fields: { amount: "54.90", lines: [{ category_id: 1, amount: "54.90" }] },
  });
});

test("a negative withdrawal is a deposit", () => {
  expect(read({ outgoing: "-20", lines: [line("Food")] })).toMatchObject({
    fields: { amount: "20.00", lines: [{ category_id: 1, amount: "20.00" }] },
  });
});

test("an entry with the amount zero is possible, for a cancelled cheque", () => {
  expect(read({ outgoing: "0", lines: [line("Food")] })).toMatchObject({ fields: { amount: "0.00", lines: [{ amount: "0.00" }] } });
});

test("a salary with taxes and pension", () => {
  const lines = [line("Salary", "20,000"), line("Food", "-3000"), line("[Bank B]", "-2800"), newLine()];
  expect(read({ date: "05/03/2026", incoming: "14200", lines })).toMatchObject({
    fields: {
      amount: "14200.00",
      lines: [
        { category_id: 4, amount: "20000.00" }, { category_id: 1, amount: "-3000.00" }, { account_id: 2, amount: "-2800.00" },
      ],
    },
  });
});

test("in a payment, the lines are parts of the payment, and one of them can get what remains", () => {
  const lines = [line("Food", "300"), line("Pet food")];
  expect(read({ outgoing: "350", lines })).toMatchObject({
    fields: { amount: "-350.00", lines: [{ amount: "-300.00" }, { amount: "-50.00" }] },
  });
  expect(divide(typed({ outgoing: "350", lines }), "ILS")).toEqual({
    parts: [{ amount: "300.00" }, { amount: "50.00" }], sum: "350.00", rest: "0.00",
  });
});

test.each<[string, Partial<EntryText>, object]>([
  ["nothing", {}, { amount: "Type an amount.", "side.0": "Choose a category, or an account for a transfer." }],
  ["only an amount", { outgoing: "5" }, { "side.0": "Choose a category, or an account for a transfer." }],
  ["only empty lines", { outgoing: "5", lines: [newLine(), newLine()] }, { "side.0": "Choose a category, or an account for a transfer." }],
  ["an unknown category", { outgoing: "5", lines: [line("Fod")] }, { "side.0": 'There is no category or account with the name "\u2068Fod\u2069".' }],
  ["two amounts", { outgoing: "5", incoming: "6", lines: [line("Food")] }, { amount: "Only one of the two amounts can be used." }],
  ["another currency", { outgoing: "$5", lines: [line("Food")] }, { amount: "The sign $ does not fit, because this amount is in ILS." }],
  ["no date", { date: "31/2", outgoing: "5", lines: [line("Food")] }, { date: "Enter a date as day/month/year, for example 05/01/2026." }],
  ["a difference", { outgoing: "350", lines: [line("Food", "300"), line("Pet food", "49.99")] }, { lines: "The lines do not add up to the amount. 0.01 remain." }],
  ["too much", { incoming: "350", lines: [line("Food", "300"), line("Pet food", "51")] }, { lines: "The lines do not add up to the amount. -1.00 remain." }],
  ["two lines without an amount", { outgoing: "9", lines: [line("Food"), line("Pet food")] }, { "amount.1": "Type an amount." }],
  ["a line for which nothing remains", { outgoing: "9", lines: [line("Food", "9"), line("Pet food")] }, { "amount.1": "Type an amount." }],
  ["a line without a category", { outgoing: "9", lines: [line("Food", "4"), line("", "5")] }, { "side.1": "Choose a category, or an account for a transfer." }],
])("refuses %s", (_, changes, mistakes) => {
  expect(read(changes)).toEqual({ mistakes });
});

test("refuses a date before the opening of any account that takes part", () => {
  const begins = (name: string, day: string) =>
    `The account "\u2068${name}\u2069" begins on ${day}. An entry cannot be earlier. If the account is older, correct its opening date first.`;
  expect(read({ date: "4/1/26", outgoing: "5", lines: [line("Food")] })).toEqual({ mistakes: { date: begins("Bank A", "05/01/2026") } });
  expect(read({ date: "28/2/26", outgoing: "5", lines: [line("[Bank B]")] })).toEqual({ mistakes: { date: begins("Bank B", "01/03/2026") } });
});

test("a payee that was not touched stays the same one, even if its name could mean another", () => {
  const entry = { payee: "Shop", outgoing: "5", lines: [line("Food")] };
  expect(read(entry, { id: 7, name: "Shop" })).toMatchObject({ fields: { payee_id: 7, payee_name: null } });
  expect(read({ ...entry, payee: "shop" }, { id: 7, name: "Shop" })).toMatchObject({ fields: { payee_id: null, payee_name: "shop" } });
  expect(read({ ...entry, payee: "" }, { id: null, name: null })).toMatchObject({ fields: { payee_id: null, payee_name: null } });
  expect(read({ ...entry, payee: "" }, { id: 7, name: "Shop" })).toMatchObject({ fields: { payee_id: null, payee_name: "" } });
});

test("the comment of an only line becomes the one of the entry, because nobody would see it otherwise", () => {
  const lines = [line("Food", "", { comment: "Bread" }), newLine()];
  expect(read({ outgoing: "5", lines })).toMatchObject({ fields: { comment: "Bread", lines: [{ comment: null }] } });
  expect(read({ outgoing: "5", comment: "Milk", lines })).toMatchObject({ fields: { comment: "Milk", lines: [{ comment: "Bread" }] } });
});

test("typing one amount empties the other", () => {
  const entry = typed({ outgoing: "5" });
  expect(withAmount(entry, "incoming", "6")).toMatchObject({ outgoing: "", incoming: "6" });
  expect(withAmount(entry, "incoming", "")).toMatchObject({ outgoing: "5", incoming: "" });
});

const inDollars = (amount: string, other_amount: string) => line("[Dollars]", amount, { account_id: 3, other_amount });

test("an exchange has an amount in both currencies, in the same direction", () => {
  expect(read({ outgoing: "3,662", lines: [inDollars("3650", "1,000.00"), line("Bank fees", "12")] })).toMatchObject({
    fields: {
      amount: "-3662.00",
      lines: [
        { account_id: 3, amount: "-3650.00", other_amount: "-1000.00" },
        { category_id: 7, amount: "-12.00", other_amount: null },
      ],
    },
  });
  expect(read({ incoming: "3650", lines: [inDollars("", "1000")] })).toMatchObject({
    fields: { amount: "3650.00", lines: [{ amount: "3650.00", other_amount: "1000.00" }] },
  });
  expect(read({ outgoing: "3650", lines: [inDollars("", "")] })).toEqual({ mistakes: { "other_amount.0": "Enter the amount in USD." } });
  expect(read({ outgoing: "3650", lines: [inDollars("", "-1000")] })).toMatchObject({ mistakes: { "other_amount.0": expect.stringMatching(/same sign/) as string } });
  expect(read({ outgoing: "3650", lines: [inDollars("", "₪1000")] })).toMatchObject({ mistakes: { "other_amount.0": expect.stringMatching(/USD/) as string } });
});

test("a second amount does not count after its account was replaced by one in the same currency", () => {
  expect(read({ date: "05/03/2026", outgoing: "5", lines: [line("[Bank B]", "", { account_id: 2, other_amount: "9" })] })).toMatchObject({
    fields: { lines: [{ account_id: 2, amount: "-5.00", other_amount: null }] },
  });
});

test("a purchase abroad keeps its original amount", () => {
  const food = [line("Food")];
  expect(read({ outgoing: "365", original_currency: "USD", original_amount: "100", lines: food })).toMatchObject({
    fields: { amount: "-365.00", original_currency: "USD", original_amount: "-100.00" },
  });
  expect(read({ outgoing: "365", original_currency: "USD", lines: food })).toEqual({ mistakes: { original_amount: "Enter the amount in USD." } });
  // The field is not shown for an exchange, nor for the currency of the account.
  expect(read({ outgoing: "365", original_currency: "USD", original_amount: "100", lines: [inDollars("", "100")] })).toMatchObject({
    fields: { original_currency: null, original_amount: null },
  });
  expect(read({ outgoing: "365", original_currency: "ILS", original_amount: "100", lines: food })).toMatchObject({
    fields: { original_currency: null, original_amount: null },
  });
});

test("a typed rate is only sent where one is needed", () => {
  const inDollarAccount = (changes: Partial<EntryText>, base = "ILS") =>
    readEntry(typed(changes), { account: dollars, accounts, sides: sidesOf(dollars, categories, accounts), base });
  const lines = [line("Food")];
  expect(inDollarAccount({ outgoing: "5", rate: "3.65", lines })).toMatchObject({ fields: { rate: "3.65" } });
  expect(inDollarAccount({ outgoing: "5", rate: "3,65", lines })).toMatchObject({ mistakes: { rate: expect.stringMatching(/point/) as string } });
  expect(inDollarAccount({ outgoing: "5", rate: "3.65", lines }, "USD")).toMatchObject({ fields: { rate: null } });
  const exchange = [line("[Bank A]", "", { account_id: 1, other_amount: "18.25" })];
  expect(inDollarAccount({ outgoing: "5", rate: "3.65", lines: exchange })).toMatchObject({ fields: { rate: null } });
});

test("an exchange and a purchase abroad are changed in the window, where both amounts can be seen", () => {
  const exchange = row({
    amount: "-3650.00", total: "-3650.00",
    lines: [{ category_id: null, account_id: 3, is_adjustment: false, amount: "-3650.00", other_amount: "-1000.00", comment: null }],
  });
  const received: Row = { ...exchange, amount: "1000.00", currency_code: "USD", line: 0 };
  const abroad = row({ original_currency: "USD", original_amount: "-100.00" });
  expect([exchange, received, abroad].map(fitsInRow)).toEqual([false, false, false]);
  for (const one of [exchange, received]) {
    expect(textOf(one, sides)).toMatchObject({
      accountId: 1, entry: { outgoing: "3,650.00", lines: [{ text: "[Dollars]", amount: "", other_amount: "1,000.00" }] },
    });
  }
  const { entry } = textOf(abroad, sides);
  expect(entry).toMatchObject({ original_currency: "USD", original_amount: "100.00" });
  expect([hasForeignAmount(entry), hasForeignAmount(newEntry("2026-01-05"))]).toEqual([true, false]);
});

test("only a typed rate stands in the field, and a duplicate gets the rate of its own day", () => {
  const rate = { from_currency: "USD", to_currency: "ILS", rate: "3.6500", date: "2026-01-05", is_old: false };
  expect(textOf(row({ recorded_rate: { ...rate, source: "manual" } }), sides).entry.rate).toBe("");
  const { entry } = textOf(row({ recorded_rate: { ...rate, source: "typed" } }), sides);
  expect(entry.rate).toBe("3.6500");
  expect(copyOf(entry, "06/01/2026", sides).rate).toBe("");
});

test("what an exchange brought the last time is not filled in", () => {
  const lines = [{ category_id: null, account_id: 3, is_adjustment: false, amount: "-3650.00", other_amount: "-1000.00", comment: null }];
  expect(fillIn(typed({ payee: "Bank" }), null, { amount: "-3650.00", lines, category_ids: [] }, sides).entry).toMatchObject({
    outgoing: "3,650.00", lines: [{ text: "[Dollars]", other_amount: "" }],
  });
});

const transfer: Row = row({
  amount: "-1000.00", total: "-1000.00", lines: [{ category_id: null, account_id: 2, is_adjustment: false, amount: "-1000.00", other_amount: null, comment: null }],
});

test("shows an entry as it was typed, and reads it back unchanged", () => {
  const split = row({
    amount: "-350.00", total: "-350.00", payee: "Corner Shop", payee_id: 7, reference: "12", comment: "Monthly",
    lines: [
      { category_id: 1, account_id: null, is_adjustment: false, amount: "-400.00", other_amount: null, comment: "Bread" },
      { category_id: null, account_id: 2, is_adjustment: false, amount: "50.00", other_amount: null, comment: null },
    ],
  });
  const { accountId, entry } = textOf(split, sides);
  expect(accountId).toBe(1);
  expect(entry).toMatchObject({ outgoing: "350.00", incoming: "", lines: [{ text: "Food", amount: "400.00" }, { text: "[Bank B]", amount: "-50.00" }] });
  expect(readEntry({ ...entry, date: "05/03/2026" }, { account: bank, accounts, sides, base: "ILS", payee: { id: 7, name: "Corner Shop" } })).toMatchObject({
    fields: {
      payee_id: 7, reference: "12", comment: "Monthly", amount: "-350.00",
      lines: [{ category_id: 1, amount: "-400.00", comment: "Bread" }, { account_id: 2, amount: "50.00" }],
    },
  });
});

test("an adjustment after a reconciliation stays one, until it gets a category", () => {
  const made = row({
    amount: "-5.00", total: "-5.00", payee: null, payee_id: null, comment: "Unknown",
    lines: [{ category_id: null, account_id: null, is_adjustment: true, amount: "-5.00", other_amount: null, comment: null }],
  });
  const { entry } = textOf(made, sides);
  expect([entry.lines[0]?.text, fitsInRow(made)]).toEqual(["Reconciliation adjustment", true]);
  const context = { account: bank, accounts, sides, base: "ILS" };
  const saved = (text: string) => readEntry({ ...entry, date: "05/03/2026", outgoing: "6", lines: [{ ...newLine(), text }] }, context);
  expect(saved("Reconciliation adjustment")).toMatchObject({ fields: { lines: [{ category_id: null, is_adjustment: true, amount: "-6.00" }] } });
  expect(saved("Food")).toMatchObject({ fields: { lines: [{ category_id: 1, is_adjustment: false }] } });
});

test("a transfer can be changed from both sides, and a split only as a whole", () => {
  expect(textOf(transfer, sides)).toMatchObject({ accountId: 1, entry: { outgoing: "1,000.00", lines: [{ text: "[Bank B]", amount: "" }] } });
  const received: Row = { ...transfer, amount: "1000.00", line: 0 };
  expect(textOf(received, sidesOf(other, categories, accounts))).toMatchObject({
    accountId: 2, entry: { outgoing: "", incoming: "1,000.00", lines: [{ text: "[Bank A]", account_id: 1, amount: "" }] },
  });
  expect([fitsInRow(transfer), fitsInRow(received)]).toEqual([true, true]);
  const withComment = { ...received, lines: [{ category_id: null, account_id: 2, is_adjustment: false, amount: "-1000.00", other_amount: null, comment: "Rent" }] };
  expect(fitsInRow(withComment)).toBe(false);
  expect(textOf(withComment, sides)).toMatchObject({ accountId: 1, entry: { outgoing: "1,000.00" } });
});

test("the last entry of a payee fills only what the user has not typed", () => {
  const remembered = { amount: "-54.90", lines: [{ category_id: 1, account_id: null, is_adjustment: false, amount: "-54.90", other_amount: null, comment: null }], category_ids: [1] };
  const { entry: first, filled } = fillIn(typed({ payee: "Corner Shop" }), null, remembered, sides);
  expect(first).toMatchObject({ outgoing: "54.90", incoming: "", lines: [{ text: "Food", amount: "" }] });
  expect(fillIn(typed({ outgoing: "5" }), null, remembered, sides).entry).toMatchObject({ outgoing: "5", lines: [{ text: "Food" }] });
  expect(fillIn(typed({ lines: [line("Pet")] }), null, remembered, sides).entry).toMatchObject({ outgoing: "54.90", lines: [{ text: "Pet" }] });

  // Another payee replaces what was filled in for the first one, but not what was typed since then.
  const salary = { amount: "100.00", lines: [{ category_id: 4, account_id: null, is_adjustment: false, amount: "100.00", other_amount: null, comment: null }], category_ids: [4] };
  expect(fillIn(first, filled, salary, sides).entry).toMatchObject({ outgoing: "", incoming: "100.00", lines: [{ text: "Salary" }] });
  expect(fillIn({ ...first, outgoing: "60" }, filled, salary, sides).entry).toMatchObject({ outgoing: "60", incoming: "", lines: [{ text: "Salary" }] });
  const nothing = { amount: null, lines: [], category_ids: [] };
  expect(isEmpty(fillIn(first, filled, nothing, sides).entry)).toBe(false); // the payee
  expect(fillIn(first, filled, nothing, sides).entry).toMatchObject({ outgoing: "", incoming: "", lines: [newLine()] });

  // Also when the first payee has found the amount and the category already typed.
  const own = fillIn(typed({ outgoing: "5", lines: [line("Pet")] }), null, remembered, sides);
  expect(own.filled).toEqual({ amount: null, lines: null });
  expect(fillIn(own.entry, own.filled, salary, sides).entry).toEqual(own.entry);
});

test("a duplicate has another date and no reference, and only categories that are still offered", () => {
  const entry = typed({ reference: "7", payee: "Shop", outgoing: "5.00", lines: [line("Smoking", "", { category_id: 5 })] });
  expect(copyOf(entry, "06/01/2026", sides)).toEqual({
    ...entry, date: "06/01/2026", reference: "", lines: [newLine()],
  });
  const usual = typed({ lines: [line("Food", "", { category_id: 1 })] });
  expect(copyOf(usual, "06/01/2026", sides).lines).toEqual(usual.lines);
});

test("only the date does not make an entry unsaved work", () => {
  expect(isEmpty(newEntry("2026-01-05"))).toBe(true);
  expect(isEmpty(typed({ comment: "x" }))).toBe(false);
  expect(isEmpty(typed({ lines: [newLine(), newLine()] }))).toBe(false);
});

test("finds the place of a mistake that the server reports", () => {
  expect(placeOf("lines", typed({}))).toBe("side.0");
  expect(placeOf("lines", typed({ lines: [newLine(), newLine()] }))).toBe("lines");
  expect([placeOf("payee_name", typed({})), placeOf("version", typed({})), placeOf(null, typed({}))]).toEqual(["payee", null, null]);
});
