import { expect, test } from "vitest";
import { type Cell, destination, type Extent } from "./moves";

const usual: Extent = { count: 100, columns: ["date", "payee", "balance"], page: 20, hasEntry: true };

/** Where a key leads from a cell, written like "5:payee". The tests run as on Windows, so the command key is Ctrl. */
function press(from: string, key: string, more: Partial<Extent> & { isText?: boolean } = {}): string | null {
  const [row = "", column = ""] = from.split(":");
  const names = key.split("+");
  const event = {
    key: names.at(-1) ?? "", code: "", metaKey: false,
    ctrlKey: names.includes("Ctrl"), shiftKey: names.includes("Shift"), altKey: names.includes("Alt"),
  };
  const cell = { index: row === "new" ? null : Number.parseInt(row, 10), column } as Cell;
  const { isText = false, ...extent } = more;
  const to = destination(cell, event, { ...usual, ...extent }, isText);
  return to && `${to.index ?? "new"}:${to.column}`;
}

test.each([
  ["5:payee", "ArrowUp", "4:payee"],
  ["0:payee", "ArrowUp", "0:payee"],
  ["5:payee", "ArrowDown", "6:payee"],
  ["99:payee", "ArrowDown", "new:payee"],
  ["new:payee", "ArrowUp", "99:payee"],
  ["new:payee", "ArrowDown", null],
  ["50:payee", "PageUp", "30:payee"],
  ["5:payee", "PageUp", "0:payee"],
  ["new:payee", "PageUp", "80:payee"],
  ["50:payee", "PageDown", "70:payee"],
  ["90:payee", "PageDown", "99:payee"],
  ["99:payee", "PageDown", "new:payee"],
  ["new:payee", "PageDown", null],
  ["5:payee", "ArrowLeft", "5:date"],
  ["5:date", "ArrowLeft", "5:date"],
  ["5:payee", "ArrowRight", "5:balance"],
  ["5:balance", "ArrowRight", "5:balance"],
  ["5:payee", "Home", "5:date"],
  ["5:payee", "End", "5:balance"],
  ["new:payee", "Ctrl+Home", "0:payee"],
  ["new:payee", "Ctrl+End", "99:payee"],
  ["5:payee", "Ctrl+End", "99:payee"],
  ["5:payee", "Ctrl+ArrowDown", null],
  ["5:payee", "Shift+ArrowDown", null],
  ["5:payee", "Alt+ArrowDown", null],
  ["5:payee", "a", null],
])("from %s, the key %s leads to %s", (from, key, expected) => {
  expect(press(from, key)).toBe(expected);
});

test("in a text, the keys that move the cursor belong to the text", () => {
  for (const key of ["ArrowLeft", "ArrowRight", "Home", "End"]) expect(press("5:payee", key, { isText: true })).toBeNull();
  expect(press("5:payee", "ArrowDown", { isText: true })).toBe("6:payee");
  expect(press("5:payee", "Ctrl+Home", { isText: true })).toBe("0:payee");
});

test("without a row for a new entry, the list ends with its last row", () => {
  expect(press("99:payee", "ArrowDown", { hasEntry: false })).toBe("99:payee");
  expect(press("99:payee", "PageDown", { hasEntry: false })).toBe("99:payee");
});

test("an empty list has only the row for a new entry", () => {
  for (const key of ["ArrowUp", "PageUp", "Ctrl+Home", "Ctrl+End"]) {
    const to = press("new:payee", key, { count: 0 });
    expect(to === null || to === "new:payee").toBe(true);
  }
});
