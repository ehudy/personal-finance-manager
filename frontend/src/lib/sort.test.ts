import { expect, test } from "vitest";
import { BEGINS, byName, comparable, CONTAINS, fit, HAS_WORD, matches, SAME } from "./sort";

test("sorts names like people do", () => {
  const names = ["card 10", "Bank", "Card 2", "בנק", "bakery"].map((name) => ({ name }));
  expect(names.sort(byName).map(({ name }) => name)).toEqual(["bakery", "Bank", "Card 2", "card 10", "בנק"]);
});

test("finds a part of a name", () => {
  expect(matches("Corner  Shop", " corner shop")).toBe(true);
  expect(matches("Corner Shop", "")).toBe(true);
  expect(matches("Corner Shop", "bakery")).toBe(false);
  expect(matches("Café Example", "cafe")).toBe(true);
  expect(matches('דוגמה בע"מ', "בע״מ")).toBe(true);
});

test.each([
  ["Corner Shop", "corner shop", SAME],
  ["Corner Shop", "Cor", BEGINS],
  ["Food: Groceries", "gro", HAS_WORD],
  ["Food: Groceries", "food gro", BEGINS],
  ["Corner Shop", "orn", CONTAINS],
  ["Corner Shop", "bakery", null],
])("%j fits to %j as %j", (name, typed, expected) => {
  expect(fit(comparable(name), comparable(typed))).toBe(expected);
});
