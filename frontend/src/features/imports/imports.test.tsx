import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { EntryOnStatement, FileMapping, FilePreview, ImportDetails, ImportRow } from "../../api/client";
import { account, type Answers, category, payee, show } from "../../test-tools";
import { sidesOf } from "../register/sides";
import { letterFor } from "./file";
import { textFor } from "./Missing";

const mapping: FileMapping = {
  sheet: null, encoding: "utf-8", header_row: 1, date_column: 0, date_format: "dmy", amount_column: 2, is_reversed: false, out_column: null,
  in_column: null, decimal_mark: "point", reference_column: null, description_column: 1, more_column: null,
};
const NO_ROWS = { new: 0, matched: 0, created: 0, duplicate: 0, ignored: 0, error: 0 };
const preview: FilePreview = {
  format: "csv", sheets: [], mapping, template: null, columns: ["Date", "Text", "Sum"],
  beginning: [["Date", "Text", "Sum"], ["05/01/2026", "SHOP", "-50"]],
  rows: [{ number: 2, state: "new", reason: null, date: "2026-01-05", amount: "-50.00", reference: null, description: "SHOP" }],
  counts: { ...NO_ROWS, new: 1 }, money_in: "0.00", money_out: "50.00", date_from: "2026-01-05", date_to: "2026-01-05", imported_at: null,
};
const entry = (id: number, more: Partial<EntryOnStatement> = {}): EntryOnStatement => ({
  posting_id: id, transaction_id: id + 100, date: "2026-01-04", amount: "-50.00", description: `Shop ${id}`, reference: null,
  is_reconciled: false, ...more,
});
const line = (id: number, more: Partial<ImportRow> = {}): ImportRow => ({
  id, number: id, cells: [], state: "new", reason: null, date: "2026-01-05", amount: "-50.00", reference: null, description: `SHOP ${id}`,
  entry: null, suggestion: null, is_certain: false, payee_id: null, category_id: null, ...more,
});
const details = (rows: ImportRow[], more: Partial<ImportDetails> = {}): ImportDetails => ({
  id: 3, account_id: 1, file_name: "bank.csv", created_at: "2026-02-01T10:00:00", is_undone: false, counts: { ...NO_ROWS, new: rows.length },
  reconciliation_id: null, date_from: "2026-01-05", date_to: "2026-01-05", rows, unmatched: [], unmatched_count: 0, ...more,
});

const open = (address: string, more: Answers = {}) => show(address, {
  "GET /api/accounts": [account], "GET /api/categories": [category(1, "Food"), category(2, "Salary", { kind: "income" })],
  "GET /api/payees": [payee(7, "Corner Shop")], "GET /api/imports": [], "GET /api/import-templates": [],
  "GET /api/reconciliations": [{ account_id: 1, open_entries: 0, last: null, in_progress: null, needs_review: 0 }], ...more,
});

test("columns have the letters of a spreadsheet", () => {
  expect([0, 25, 26, 51, 52].map(letterFor)).toEqual(["A", "Z", "AA", "AZ", "BA"]);
});

test("a row becomes an entry that keeps what the bank says", () => {
  const sides = sidesOf(account, [category(1, "Food")], [account]);
  const same = textFor(line(2, { reference: "77" }), { payee: "SHOP 2", side: "food" }, { sides });
  expect(same).toMatchObject({ date: "05/01/2026", reference: "77", payee: "SHOP 2", comment: "", outgoing: "50.00", incoming: "" });
  expect(same.lines).toMatchObject([{ text: "Food", category_id: 1 }]);
  const other = textFor(line(2, { amount: "9000.00" }), { payee: "Employer", side: "Unknown" }, { sides });
  expect(other).toMatchObject({ comment: "SHOP 2", outgoing: "", incoming: "9,000.00" });
  expect(other.lines).toMatchObject([{ text: "Unknown", category_id: null }]);
});

test("a file is read, its columns are corrected, and it is imported as the user sees it", async () => {
  const { user, sent, router } = open("/import/new?account=1", {
    "POST /api/statement-files/preview": (body) => ({ ...preview, mapping: (body as { mapping: FileMapping | null }).mapping ?? mapping }),
    "POST /api/statement-files/import": { id: 3 }, "GET /api/imports/3": details([]),
  });
  await user.upload(await screen.findByLabelText("File of the bank"), new File(["Date,Text,Sum"], "bank.csv", { type: "text/csv" }));
  expect(within(await screen.findByRole("table", { name: "Rows of the file" })).getByText("SHOP")).toBeVisible();
  expect(sent[0]?.body).toEqual({
    account_id: 1, file_name: "bank.csv", content: btoa("Date,Text,Sum"), mapping: null, sheet: null, encoding: null,
  });
  await user.selectOptions(screen.getByLabelText("Money that goes out"), "Has no sign (many cards)");
  await user.selectOptions(screen.getByLabelText("Amounts are"), "In two columns, out and in");
  await user.selectOptions(screen.getByLabelText("Money in (credit)"), "B: Text");
  await user.type(screen.getByLabelText("Remember the columns as (optional)"), "My bank");
  await waitFor(() => { expect(screen.getByRole("button", { name: "Continue" })).not.toHaveAttribute("aria-disabled"); });
  await user.click(screen.getByRole("button", { name: "Continue" }));
  await waitFor(() => { expect(router.state.location.pathname).toBe("/import/3"); });
  expect(sent.at(-1)?.body).toEqual({
    account_id: 1, file_name: "bank.csv", content: btoa("Date,Text,Sum"), template_name: "My bank",
    mapping: { ...mapping, amount_column: null, out_column: 2, in_column: 1, is_reversed: false },
  });
});

test("a file that is too large does not even leave the page", async () => {
  const { user, sent } = open("/import/new?account=1");
  const file = new File(["x"], "bank.csv", { type: "text/csv" });
  Object.defineProperty(file, "size", { value: 5_000_001 });
  await user.upload(await screen.findByLabelText("File of the bank"), file);
  expect(await screen.findByText("This file is larger than 5 MB.")).toBeVisible();
  expect(sent).toEqual([]);
});

test("only certain matches are accepted together", async () => {
  const rows = [
    line(2, { suggestion: entry(21), is_certain: true }), line(3, { suggestion: entry(22), is_certain: true }),
    line(4, { suggestion: entry(23) }),
  ];
  const { user, sent } = open("/import/3", { "GET /api/imports/3": details(rows), "POST /api/imports/3/match": null });
  await user.click(await screen.findByRole("button", { name: "Match the 2 that are certain" }));
  await waitFor(() => { expect(sent).toHaveLength(1); });
  expect(sent[0]?.body).toEqual({ matches: [{ row_id: 2, posting_id: 21 }, { row_id: 3, posting_id: 22 }] });
});

test("a suggestion that is wrong becomes a missing entry, and its own entry is free again", async () => {
  const { user } = open("/import/3", { "GET /api/imports/3": details([line(4, { suggestion: entry(23) })]) });
  await user.click(await screen.findByRole("button", { name: "Other possibilities for row 4" }));
  await user.click(screen.getByRole("menuitem", { name: "It is not in the register yet" }));
  expect(screen.getByRole("heading", { name: "Not in the register yet (1)" })).toBeVisible();
  expect(within(screen.getByRole("table", { name: "Entries that are not in the file" })).getByText("Shop 23")).toBeVisible();
});

test("missing entries need a category, and nothing is added before all of them have one", async () => {
  const rows = [line(2, { payee_id: 7, category_id: 1 }), line(3, { amount: "9000.00", description: "EMPLOYER" })];
  const { user, sent } = open("/import/3", { "GET /api/imports/3": details(rows), "POST /api/imports/3/entries": null });
  expect(await screen.findByLabelText("Payee for row 2")).toHaveValue("Corner Shop");
  await user.click(screen.getByRole("button", { name: "Add all 2 to the register" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Choose a category, or an account for a transfer.");
  expect(screen.getByLabelText("Category for row 3")).toBeInvalid();
  expect(sent).toEqual([]);
  await user.type(screen.getByLabelText("Category for rows without one"), "Sal{Enter}");
  await user.click(screen.getByRole("checkbox", { name: "Remember what the bank calls each payee" }));
  await user.click(screen.getByRole("button", { name: "Add all 2 to the register" }));
  await waitFor(() => { expect(sent).toHaveLength(1); });
  const { entries } = sent[0]?.body as { entries: unknown[] };
  expect(entries).toMatchObject([
    {
      row_id: 2, knows_payee: false,
      entry: { account_id: 1, date: "2026-01-05", payee_name: "Corner Shop", comment: "SHOP 2", amount: "-50.00", lines: [{ category_id: 1, amount: "-50.00" }] },
    },
    { row_id: 3, knows_payee: false, entry: { payee_name: "EMPLOYER", amount: "9000.00", lines: [{ category_id: 2 }] } },
  ]);
});

test("rows that could not be read are never called done", async () => {
  const rows = [line(2, { state: "error", reason: "The amount cannot be read.", amount: null }), line(3, { state: "matched", entry: entry(21) })];
  const { user, sent } = open("/import/3", { "GET /api/imports/3": details(rows), "POST /api/imports/3/unmatch": null });
  expect(await screen.findByRole("heading", { name: "Could not be read (1)" })).toBeVisible();
  expect(screen.queryByText("Every row of the file is done.")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Take back row 3" }));
  await waitFor(() => { expect(sent).toEqual([{ to: "POST /api/imports/3/unmatch", body: { row_ids: [3] } }]); });
});
