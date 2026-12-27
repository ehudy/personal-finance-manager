import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { BackupPreview, QuickenChoices, QuickenPreview, QuickenReport } from "../../api/client";
import { account, type Answers, bank, cards, refusal, show } from "../../test-tools";

const NOTHING = { encoding: null, date_order: null, currency_code: null, accounts: [], with_similar: false, shares_without_cost: false };
const planned: QuickenPreview["accounts"][number] = {
  name: "Checking", quicken_type: "Bank", is_named_by_file: false, is_investment: false, account_id: null, new_name: "Checking",
  account_type_id: 1, currency_code: "ILS", records: 12, new: 12, date_from: "2000-01-05", date_to: "2000-03-03",
  opening_balance: "12000.00", quicken_balance: "9207.40",
};
const preview: QuickenPreview = {
  seen: "first", encoding: "cp1255", letters: [{ encoding: "cp1255", samples: ["ארנק"] }, { encoding: "cp1252", samples: ["àøð÷"] }],
  date_order: "month", date_is_certain: false, dates: [{ text: "1/ 5' 0", as_day: "2000-05-01", as_month: "2000-01-05" }],
  decimal_sign: ".", records: 13, new: 12, transfers: 1, one_sided: 0, known: 0, left_out: 0, similar: 0, payees: 3, quotes: 0,
  shares_without_cost: 0, accounts: [planned, { ...planned, name: "Mortgage", new_name: "Mortgage", quicken_type: "Oth L", account_type_id: null }],
  categories: [{ kind: "expense", name: "Food: Groceries", is_new: true }], securities: [],
  entries: [{ date: "2000-01-05", account: "Checking", payee: "Employer", text: "Salary", amount: "9500.00", state: "new" }], notes: [],
  review: [{ kind: "problem", file: "all.qif", line: 12, account: "Checking", date: null, amount: null, text: "Shop", reason: "The date cannot be read." }],
  obstacles: ["Say whether the day or the month comes first in the dates."],
};
const report: QuickenReport = {
  files: ["all.qif"], backup: "/Backups/PFM-1-full.zip",
  counts: {
    records: 13, entries: 11, transfers: 1, one_sided: 0, known: 0, left_out: 0, problems: 1, reconciled: 5, cleared: 0, accounts: 2,
    categories: 1, payees: 3, securities: 0, quotes: 0,
  },
  accounts: [
    {
      quicken_name: "Checking", account_id: 1, name: "Everyday", currency_code: "ILS", records: 13, imported: 12, quicken_balance: "9207.40",
      balance: "9217.40", difference: "10.00", reasons: ["Not imported: 1 record"],
    },
    {
      quicken_name: "Fund", account_id: 2, name: "Fund", currency_code: "ILS", records: 0, imported: 0, quicken_balance: null,
      balance: "300.00", difference: null, reasons: [],
    },
  ],
  holdings: [], years: [], notes: [], review: preview.review,
};
const done = (more: Partial<QuickenReport> = {}) => ({ id: 4, created_at: "2026-02-01T10:00:00", report: { ...report, ...more } });

const open = (address: string, more: Answers = {}) => show(address, {
  "GET /api/accounts": [account], "GET /api/account-types": [bank, cards], "GET /api/quicken": [], "GET /api/imports": [],
  "GET /api/import-templates": [], ...more,
});
const file = (name: string) => new File(["!Type:Bank"], name);

test("the files are read, the user says what they mean, and exactly that is imported", async () => {
  const { user, sent, router } = open("/import/quicken", {
    "POST /api/quicken/preview": (body) => {
      const { choices } = body as { choices: QuickenChoices };
      return choices.date_order === null ? preview : { ...preview, seen: "second", obstacles: [], date_order: choices.date_order };
    },
    "POST /api/quicken/import": { id: 4 }, "GET /api/quicken/4": done(),
  });
  await user.upload(await screen.findByLabelText("Files of Quicken"), [file("one.qif"), file("two.QIF")]);
  const files = [{ name: "one.qif", content: btoa("!Type:Bank") }, { name: "two.QIF", content: btoa("!Type:Bank") }];
  expect(await screen.findByText(/^Say whether the day/)).toBeVisible();
  expect(sent[0]?.body).toEqual({ files, choices: NOTHING });
  expect(screen.getByRole("button", { name: "Import" })).toBeDisabled();
  expect(screen.getByText("The date cannot be read.")).toBeVisible();
  await user.click(screen.getByRole("radio", { name: "The month comes first" }));
  await waitFor(() => { expect(screen.queryByText(/^Say whether the day/)).toBeNull(); });
  await user.selectOptions(screen.getByLabelText("Type of Checking"), "Credit cards");
  await user.selectOptions(screen.getByLabelText("Account for Mortgage"), `${account.name} (ILS)`);
  const accounts = [
    { name: "Checking", account_id: null, account_type_id: 2, currency_code: null },
    { name: "Mortgage", account_id: 1, account_type_id: null, currency_code: null },
  ];
  await waitFor(() => { expect(sent.at(-1)?.body).toEqual({ files, choices: { ...NOTHING, date_order: "month", accounts } }); });
  await waitFor(() => { expect(screen.getByRole("button", { name: "Import" })).not.toHaveAttribute("aria-disabled"); });
  await user.click(screen.getByRole("button", { name: "Import" }));
  await waitFor(() => { expect(router.state.location.pathname).toBe("/import/quicken/4"); });
  expect(sent.at(-1)).toEqual({
    to: "POST /api/quicken/import", body: { files, choices: { ...NOTHING, date_order: "month", accounts }, seen: "second" },
  });
});

test("if the data has changed in the meantime, the page shows the present state", async () => {
  let seen = "old";
  const { user, sent, router } = open("/import/quicken", {
    "POST /api/quicken/preview": () => ({ ...preview, seen, obstacles: [], date_is_certain: true }),
    "GET /api/quicken/4": done(),
    "POST /api/quicken/import": () => {
      if (seen === "new") return { id: 4 };
      seen = "new";
      return refusal(409, { code: "changed_meanwhile", title: "The data has changed in the meantime.", advice: "", details: [], field: null, confirmation: null });
    },
  });
  await user.upload(await screen.findByLabelText("Files of Quicken"), file("all.qif"));
  await user.click(await screen.findByRole("button", { name: "Import" }));
  expect(await screen.findByText("The data has changed in the meantime.")).toBeVisible();
  await waitFor(() => { expect(sent.map(({ to }) => to)).toEqual(["POST /api/quicken/preview", "POST /api/quicken/import", "POST /api/quicken/preview"]); });
  await waitFor(() => { expect(screen.getByRole("button", { name: "Import" })).not.toHaveAttribute("aria-disabled"); });
  await user.click(screen.getByRole("button", { name: "Import" }));
  await waitFor(() => { expect(router.state.location.pathname).toBe("/import/quicken/4"); });
  expect(sent.at(-1)?.body).toMatchObject({ seen: "new" });
});

test("a file can be taken away again, and one with the same name replaces the earlier one", async () => {
  const { user } = open("/import/quicken", { "POST /api/quicken/preview": preview });
  await user.upload(await screen.findByLabelText("Files of Quicken"), [file("one.qif"), file("two.qif")]);
  await user.upload(screen.getByLabelText("Files of Quicken"), file("one.qif"));
  const chosen = screen.getByRole("list", { name: "Chosen files" });
  await waitFor(() => { expect(within(chosen).getAllByRole("listitem").map((one) => one.textContent)).toEqual(["two.qif", "one.qif"]); });
  await user.click(screen.getByRole("button", { name: "Remove two.qif" }));
  await user.click(screen.getByRole("button", { name: "Remove one.qif" }));
  expect(screen.getByRole("button", { name: "Choose QIF files ..." })).toBeVisible();
});

test("the report says what differs, and why", async () => {
  open("/import/quicken/4", { "GET /api/quicken/4": done() });
  expect(await screen.findByText(/^Different from the files: 1 balance\. .* 1 record needs your attention\./)).toBeVisible();
  const [, checking, fund] = within(screen.getByRole("table", { name: "Balances" })).getAllByRole("row");
  expect(checking).toHaveTextContent("Not imported: 1 record");
  expect(checking).toHaveTextContent("In Quicken: Checking");
  expect(within(checking as HTMLElement).getByRole("link")).toHaveAttribute("href", "/accounts/1");
  expect(fund).toHaveTextContent("Not in the files");
});

test("an import without differences says so", async () => {
  const [, ...others] = report.accounts;
  open("/import/quicken/4", { "GET /api/quicken/4": done({ accounts: others, review: [] }) });
  expect(await screen.findByText(/^All balances, holdings, income and expenses are the same as in the files\./)).toBeVisible();
});

test("an import is undone with the backup from before", async () => {
  const contents = { accounts: 0, entries: 0, last_date: null, net_worth: "0.00", base_currency: "ILS", without_rate: [] };
  const checked: BackupPreview = {
    id: "a".repeat(64), file_name: "PFM-1-full.zip", kind: "full", created_at: "2026-02-01T09:59:00", app_version: "0.15.0",
    backup: contents, current: { ...contents, entries: 11 }, new_entries: 11,
  };
  const { user, sent } = open("/import/quicken/4", { "GET /api/quicken/4": done(), "POST /api/restore/check": checked });
  await user.click(await screen.findByRole("button", { name: "Go back to before the import ..." }));
  expect(await screen.findByRole("dialog", { name: "Replace your data by this backup?" })).toBeVisible();
  expect(sent).toEqual([{ to: "POST /api/restore/check", body: { path: "/Backups/PFM-1-full.zip" } }]);
});

test("earlier imports are listed", async () => {
  open("/import", { "GET /api/quicken": [{ id: 4, files: ["all.qif"], created_at: "2026-02-01T10:00:00", entries: 11, review: 1, differences: 2 }] });
  const table = await screen.findByRole("table", { name: "Imports from Quicken" });
  expect(within(table).getByRole("link")).toHaveAttribute("href", "/import/quicken/4");
  expect(within(table).getByText("11 entries, 2 differences, 1 to look at")).toBeVisible();
});
