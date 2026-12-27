import { expect, test } from "vitest";
import type { View } from "../../api/client";
import type { Sorting } from "./columns";
import { isFiltered, sortedBy, sortingOf, withConditions } from "./view";

const register: Sorting = { column: "date", descending: false };
const everything: Sorting = { column: "date", descending: true };

/** What a number of clicks on the same heading makes of a view. */
function clicked(times: number, column: Sorting["column"], usual: Sorting, view: View = {}): View {
  return times === 0 ? view : clicked(times - 1, column, usual, sortedBy(view, column, usual));
}

test("a heading sorts up, then down, and the third click brings back the usual order", () => {
  expect(clicked(1, "payee", register)).toEqual({ sort: "payee" });
  expect(clicked(2, "payee", register)).toEqual({ sort: "payee", descending: true });
  expect(clicked(3, "payee", register)).toEqual({});
  expect(clicked(1, "payee", register, { sort: "comment", descending: true })).toEqual({ sort: "payee" });
});

test("the heading of the usual order only turns it around", () => {
  for (const usual of [register, everything]) {
    expect(clicked(1, "date", usual)).toEqual({ descending: true });
    expect(clicked(2, "date", usual)).toEqual({});
    expect(clicked(1, "date", usual, { sort: "payee", descending: true })).toEqual({});
  }
});

test("the arrow shows the order that the rows have", () => {
  expect(sortingOf({}, register)).toEqual({ column: "date", descending: false });
  expect(sortingOf({ descending: true }, register)).toEqual({ column: "date", descending: true });
  expect(sortingOf({}, everything)).toEqual({ column: "date", descending: true });
  expect(sortingOf({ descending: true }, everything)).toEqual({ column: "date", descending: false });
  expect(sortingOf({ sort: "payee" }, everything)).toEqual({ column: "payee", descending: false });
});

test("the search stays while sorting, and the order stays while searching", () => {
  expect(sortedBy({ search: "shop", payee_id: 3 }, "payee", register)).toEqual({ search: "shop", payee_id: 3, sort: "payee" });
  expect(withConditions({ search: "old", sort: "payee", descending: true }, { payee_id: 3 })).toEqual({
    payee_id: 3, sort: "payee", descending: true,
  });
});

test("only conditions hide something", () => {
  expect(isFiltered({})).toBe(false);
  expect(isFiltered({ sort: "payee", descending: true })).toBe(false);
  expect(isFiltered({ search: "x" })).toBe(true);
  expect(isFiltered({ amount_from: "0.00" })).toBe(true);
});
