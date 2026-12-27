import { expect, test } from "vitest";
import { calculate } from "./calculate";

test.each([
  ["120 + 35.50", "155.50"],
  ["2+3*4", "14.00"],
  ["(2+3)*4", "20.00"],
  ["10-4-3", "3.00"],
  ["100/4/5", "5.00"],
  ["0.1+0.2", "0.30"], // a JavaScript number would not get this right
  ["1,234.50*2", "2469.00"],
  ["-5+2", "-3.00"],
  ["2*-3", "-6.00"],
  ["-(4-1)/-2", "1.50"],
  [".5+.25", "0.75"],
  ["5.", "5.00"],
  ["100/3*3", "100.00"], // only the result is rounded
  ["12 × 3 ÷ 4 − 1", "8.00"],
  ["9,999,999,999,999.99", "9999999999999.99"],
  ["0/5", "0.00"],
  ["-0.001", "0.00"],
])("%s is %s", (typed, amount) => {
  expect(calculate(typed)).toMatchObject({ amount });
});

test("the result is rounded to two places, halves away from zero", () => {
  expect(calculate("10/3")).toEqual({ amount: "3.33", isRounded: true });
  expect(calculate("0.01/2")).toEqual({ amount: "0.01", isRounded: true });
  expect(calculate("-0.01/2")).toEqual({ amount: "-0.01", isRounded: true });
  expect(calculate("2.675")).toEqual({ amount: "2.68", isRounded: true });
  expect(calculate("10/4")).toEqual({ amount: "2.50", isRounded: false });
});

test.each([
  ["", "Type a calculation"],
  ["5+", "Type a calculation"],
  ["*5", "Type a calculation"],
  ["5 5", "Type a calculation"],
  ["5(3)", "Type a calculation"],
  ["()", "Type a calculation"],
  ["1/0", "division by zero"],
  ["1/(2-2)", "division by zero"],
  ["(1+2", "not closed"],
  ["1+2)", "too many"],
  ["1,23+1", "Type only numbers"],
  ["1,2345", "Type only numbers"],
  ["ten", "Type only numbers"],
  ["1e5", "Type only numbers"],
  ["9999999999999.99+0.01", "too large"],
  ["1+".repeat(150), "too long"],
])("%s has no result", (typed, problem) => {
  expect(calculate(typed)).toEqual({ problem: expect.stringContaining(problem) as string });
});
