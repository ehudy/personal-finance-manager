import { expect, test } from "vitest";
import { account, category, payee } from "../../test-tools";
import { type FilterText, NO_FILTER, readFilter } from "./filter";
import { prepare } from "./payees";
import { allSides } from "./sides";

const known = prepare([
  payee(3, "Corner Shop", { aliases: [{ id: 1, name: "CORNER SHOP LTD" }] }), payee(4, "Old Shop", { is_active: false }),
]);
const sides = allSides(
  [category(1, "Food"), category(2, "Groceries", { parent_id: 1 }), category(5, "Smoking", { is_active: false })],
  [account, { ...account, id: 2, name: "Old bank", is_archived: true, currency_code: "USD" }],
);
const read = (text: Partial<FilterText>) => readFilter({ ...NO_FILTER, ...text }, known, sides);

test("an empty filter asks for nothing", () => {
  expect(read({})).toEqual({ conditions: {}, mistakes: {} });
  expect(read({ from: " ", payee: " " })).toEqual({ conditions: {}, mistakes: {} });
});

test("everything together", () => {
  const text = {
    from: "1-1-26", to: "31/12/2026", payee: "corner shop ltd", side: "groceries", lowest: "1,000", highest: "2000.5",
    direction: "outgoing",
  } as const;
  expect(read(text)).toEqual({
    conditions: {
      date_from: "2026-01-01", date_to: "2026-12-31", payee_id: 3, category_id: 2, amount_from: "1000.00", amount_to: "2000.50",
      direction: "outgoing",
    },
    mistakes: {},
  });
});

test("older entries can also be found by what is not used any more", () => {
  expect(read({ payee: "old shop" }).conditions).toEqual({ payee_id: 4 });
  expect(read({ side: "smoking" }).conditions).toEqual({ category_id: 5 });
  expect(read({ side: "[Old bank]" }).conditions).toEqual({ account_id: 2 });
});

test("a field that cannot be read is explained, and the others still count", () => {
  expect(read({ from: "31/2/26", payee: "Corn", side: "Foo", lowest: "x", highest: "0" })).toEqual({
    conditions: { amount_to: "0.00" },
    mistakes: {
      from: "Enter a date as day/month/year, for example 05/01/2026.",
      payee: "There is no payee with this name.",
      side: "There is no category or account with this name.",
      lowest: expect.stringContaining("amount") as string,
    },
  });
});
