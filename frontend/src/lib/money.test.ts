import { expect, test } from "vitest";
import { add, compareNumbers, formatMoney, isNegative, isZero, negate, readMoney } from "./money";

test.each([
  ["5000.00", undefined, "5,000.00"],
  ["-1234567.89", "ILS", "-₪1,234,567.89"],
  ["0.00", "USD", "$0.00"],
  ["-0.05", "EUR", "-€0.05"],
  ["999.99", "GBP", "£999.99"],
  ["1000.00", "CHF", "CHF 1,000.00"],
  ["9999999999999.99", "ILS", "₪9,999,999,999,999.99"],
])("shows %s in %s as %s", (amount, currency, expected) => {
  expect(formatMoney(amount, currency)).toBe(expected);
});

test.each([
  ["5000", "5000.00"],
  ["1,234.5", "1234.50"],
  ["12,345,678", "12345678.00"],
  [" -420 ", "-420.00"],
  ["\u2212420", "-420.00"],
  ["420.00-", "-420.00"],
  ["₪ 1,000", "1000.00"],
  ["1,000.00 ₪", "1000.00"],
  ["-$5", "-5.00"],
  ["$-5", "-5.00"],
  ["$ 5.00-", "-5.00"],
  ["5.00- €", "-5.00"],
  ["\u200f\u20661,000.00\u2069\u00a0₪\u200e\n", "1000.00"],
  [".5", "0.50"],
  ["5.", "5.00"],
  ["0", "0.00"],
  ["-0", "0.00"],
  ["0007", "7.00"],
  ["9999999999999.99", "9999999999999.99"],
])("reads %s as %s", (typed, amount) => {
  expect(readMoney(typed)).toEqual({ amount });
});

test.each([
  "", " ", "-", ".", "$", "abc", "1,23", "1.234,56", "12,34,567", "1,2345", "1.005", "--5", "-5-", "-$-5", "1e5", "5+5", "٥",
  // More than one amount, for example two cells of a spreadsheet. Joined, they would be a wrong one.
  "350\t4650.00", "350 4650.00", "350\n4650.00", "100 200", "1 50", "1\u00a0234.50", "10€50", "$5$", "₪5€",
])("refuses %j", (typed) => {
  expect(readMoney(typed)).toHaveProperty("problem");
});

test("the sign of another currency is never ignored", () => {
  expect(readMoney("$1,000", "USD")).toEqual({ amount: "1000.00" });
  expect(readMoney("1,000", "USD")).toEqual({ amount: "1000.00" });
  expect(readMoney("$1,000", "ILS")).toEqual({
    problem: "The sign $ does not fit, because this amount is in ILS.",
  });
});

test("refuses an amount that the server would refuse", () => {
  expect(readMoney("10000000000000")).toEqual({ problem: "The amount is too large." });
});

test("knows negative amounts and zero", () => {
  expect([isNegative("-0.01"), isNegative("0.00")]).toEqual([true, false]);
  expect([isZero("0.00"), isZero("-0.01")]).toEqual([true, false]);
});

test("adds and negates exactly", () => {
  expect([negate("5.00"), negate("-0.05"), negate("0.00")]).toEqual(["-5.00", "0.05", "0.00"]);
  expect(add([])).toBe("0.00");
  expect(add(["0.10", "0.20", "-0.30"])).toBe("0.00");
  // As JavaScript numbers, 0.1 + 0.2 is 0.30000000000000004.
  expect(add(["0.10", "0.20", "9999999999999.99"])).toBe("10000000000000.29");
});

test("numbers with different decimals are compared exactly", () => {
  expect(["10", "9.99", "-3", "0.00000001", "-3.5", "-0.5", "0"].sort(compareNumbers)).toEqual(["-3.5", "-3", "-0.5", "0", "0.00000001", "9.99", "10"]);
});
