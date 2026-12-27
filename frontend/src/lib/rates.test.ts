import { expect, test } from "vitest";
import { actualRate, describeRate, pairOf, readRate, typedRate } from "./rates";

const rate = { from_currency: "USD", to_currency: "ILS", rate: "3.6512", date: "2026-12-23", source: "bank_of_israel", is_old: false };

test.each([
  ["3.6512", "3.6512"],
  [" 3.65 ", "3.65"],
  ["4", "4.0"],
  [".27", "0.27"],
  ["0.0000000001", "0.0000000001"],
])("reads the rate %j", (typed, expected) => {
  expect(readRate(typed)).toEqual({ rate: expected });
});

test.each(["", "0", "0.00", "-3.65", "3,65", "3.65 ILS", "1.23456789012", "123456", "."])("refuses the rate %j", (typed) => {
  expect(readRate(typed)).toHaveProperty("problem");
});

test.each([
  ["1000.00", "3650.00", "3.6500"],
  ["-1000.00", "-3638.00", "3.6380"],
  ["3.00", "1.00", "0.333333"],
  ["3.00", "2.00", "0.666667"],
  ["9999999999999.99", "9999999999999.99", "1.0000"],
  ["0.00", "5.00", null],
  ["5.00", "0.00", null],
])("the amounts %s and %s say %s", (from, to, expected) => {
  expect(actualRate(from, to)).toBe(expected);
});

test("two currencies always have the same order", () => {
  const order = ["ILS", "USD", "EUR"];
  expect([pairOf("ILS", "USD", order), pairOf("USD", "ILS", order), pairOf("USD", "EUR", order)]).toEqual([
    ["USD", "ILS"], ["USD", "ILS"], ["EUR", "USD"],
  ]);
});

test("says where a rate comes from", () => {
  expect(describeRate(rate)).toBe("1 USD = 3.6512 ILS (Bank of Israel, 23/12/2026)");
  expect(describeRate({ ...rate, date: null, source: "actual" })).toBe("1 USD = 3.6512 ILS (from the two amounts)");
  expect([typedRate(rate), typedRate({ ...rate, source: "typed" }), typedRate(null)]).toEqual([null, "3.6512", null]);
});
