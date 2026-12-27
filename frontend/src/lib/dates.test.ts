import { expect, test } from "vitest";
import { daysOfMonth, formatDay, moveDay, moveMonth, readDay, spokenDay, today } from "./dates";

const NOW = "2026-12-22";

test.each([
  ["05/01/2026", "2026-01-05"],
  ["5/1/2026", "2026-01-05"],
  ["5.1.26", "2026-01-05"],
  ["5-1", "2026-01-05"],
  ["05012026", "2026-01-05"],
  ["050126", "2026-01-05"],
  [" 29/02/2024 ", "2024-02-29"],
  ["1/1/46", "2046-01-01"],
  ["1/1/47", "1947-01-01"],
  ["31/12/1900", "1900-12-31"],
])("reads %s as %s", (typed, expected) => {
  expect(readDay(typed, NOW)).toBe(expected);
});

test.each(["", "5", "31/02/2026", "29/02/2025", "13/13/2026", "0/1/2026", "1/0/2026", "2026-01-05", "1/1/1899", "1/1/2200", "5/1/226", "x"])(
  "refuses %s",
  (typed) => {
    expect(readDay(typed, NOW)).toBeNull();
  },
);

test.each([
  ["2026-02-28", "+", "2026-03-01"],
  ["2026-02-28", "=", "2026-03-01"],
  ["2024-03-01", "-", "2024-02-29"],
  ["2026-01-01", "-", "2025-12-31"],
  ["2020-05-05", "t", NOW],
  ["2020-05-05", "T", NOW],
  ["2026-02-15", "m", "2026-02-01"],
  ["2026-02-01", "m", "2026-01-01"],
  ["2026-01-01", "m", "2025-12-01"],
  ["2026-02-15", "h", "2026-02-28"],
  ["2026-02-28", "h", "2026-03-31"],
  ["2026-12-31", "h", "2027-01-31"],
  ["2026-02-15", "y", "2026-01-01"],
  ["2026-01-01", "y", "2025-01-01"],
  ["2026-02-15", "r", "2026-12-31"],
  ["2026-12-31", "r", "2027-12-31"],
  ["1900-01-01", "-", "1900-01-01"],
  ["2199-12-31", "+", "2199-12-31"],
])("moves %s with %s to %s", (from, key, expected) => {
  expect(moveDay(from, key, NOW)).toBe(expected);
});

test("other keys do nothing", () => {
  expect(moveDay("2026-01-01", "5", NOW)).toBeNull();
  expect(moveDay("2026-01-01", "constructor", NOW)).toBeNull();
});

test("shows a date and reads it again, on every day of a leap year and the next one", () => {
  let day = "2024-01-01";
  let days = 0;
  while (day < "2026-01-01") {
    expect(readDay(formatDay(day), NOW)).toBe(day);
    day = moveDay(day, "+", NOW) ?? "";
    days += 1;
  }
  expect(days).toBe(366 + 365);
});

test.each([
  ["2026-01-31", 1, "2026-02-28"],
  ["2024-01-31", 1, "2024-02-29"],
  ["2026-01-15", -1, "2025-12-15"],
  ["2026-03-31", -13, "2025-02-28"],
  ["2024-02-29", 12, "2025-02-28"],
  ["2199-12-05", 1, "2199-12-05"],
  ["1900-01-05", -1, "1900-01-05"],
])("%s and %i months are %s", (from, months, expected) => {
  expect(moveMonth(from, months)).toBe(expected);
});

test("a month is shown in complete weeks that begin with Sunday", () => {
  const january = daysOfMonth("2026-01-20");
  expect([january[0], january[4], january.at(-1), january.length]).toEqual(["2025-12-28", "2026-01-01", "2026-01-31", 35]);
  const february = daysOfMonth("2026-02-01"); // begins with a Sunday and has exactly four weeks
  expect([february[0], february.at(-1), february.length]).toEqual(["2026-02-01", "2026-02-28", 28]);
  expect(spokenDay("2026-01-05")).toBe("Monday, 5 January 2026");
});

test("today is the date on this computer", () => {
  expect(today()).toMatch(/^\d{4}-\d\d-\d\d$/);
  expect(formatDay(today())).toBe(new Date().toLocaleDateString("en-GB"));
});
