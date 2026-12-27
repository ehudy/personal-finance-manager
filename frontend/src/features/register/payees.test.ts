import { expect, test } from "vitest";
import { payee } from "../../test-tools";
import { payeeNamed, prepare, suggestPayees } from "./payees";

const known = prepare([
  payee(1, "Corner Shop", { last_used: "2026-01-05", aliases: [{ id: 1, name: "ACME 0042" }] }),
  payee(2, "Coffee House", { last_used: "2026-03-01" }),
  payee(3, "The Corner", { last_used: "2026-04-01" }),
  payee(4, "Cornwall Travel", { is_active: false }),
  payee(5, "מכולת השכונה"),
  payee(6, "Bakery"),
]);
const found = (text: string, withInactive = false) => suggestPayees(known, text, withInactive).map(({ payee: { name } }) => name);

test("names that begin with the text come first, and then the latest", () => {
  expect(found("co")).toEqual(["Coffee House", "Corner Shop", "The Corner"]);
  expect(found("corner")).toEqual(["Corner Shop", "The Corner"]);
  expect(found("השכ")).toEqual(["מכולת השכונה"]);
  expect(found("")).toEqual(["The Corner", "Coffee House", "Corner Shop", "Bakery", "מכולת השכונה"]);
  expect(found("nothing")).toEqual([]);
});

test("only a name that begins with the text is taken without choosing it", () => {
  const begins = (text: string) => suggestPayees(known, text).map((one) => one.begins);
  expect(begins("corner")).toEqual([true, false]);
  expect(begins("")).not.toContain(true);
});

test("another name of a payee is found, and shown", () => {
  expect(suggestPayees(known, "acme")).toMatchObject([{ payee: { name: "Corner Shop" }, alias: "ACME 0042", begins: true }]);
  expect(suggestPayees(known, "corner s")[0]?.alias).toBeUndefined();
});

test("inactive payees are found only by the filter", () => {
  expect(found("cornw")).toEqual([]);
  expect(found("cornw", true)).toEqual(["Cornwall Travel"]);
});

test("a complete name means one payee, however it is written", () => {
  expect(payeeNamed(known, " corner  SHOP ")?.id).toBe(1);
  expect(payeeNamed(known, "acme 0042")?.id).toBe(1);
  expect(payeeNamed(known, "cornwall travel")?.id).toBe(4); // the server also knows inactive ones
  expect(payeeNamed(known, "corner")).toBeNull();
});
