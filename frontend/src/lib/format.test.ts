import { expect, test } from "vitest";
import { formatDate, formatDateTime, formatSize } from "./format";

test("dates are day, month, year in the time of this computer", () => {
  // Without a "Z", the text is already local time.
  expect(formatDate("2026-01-05T09:07:00")).toBe("05/01/2026");
  expect(formatDateTime("2026-12-31T23:59:59")).toBe("31/12/2026, 23:59");
  const moment = new Date(2026, 6, 1, 0, 30);
  expect(formatDateTime(moment.toISOString())).toBe("01/07/2026, 00:30");
});

test("sizes are short", () => {
  expect(formatSize(1)).toBe("1 KB");
  expect(formatSize(28_672)).toBe("29 KB");
  expect(formatSize(82_340_000)).toBe("82.3 MB");
});
