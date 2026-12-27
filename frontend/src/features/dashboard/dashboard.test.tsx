import { screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { Dashboard } from "../../api/client";
import { account, category, row, show, status } from "../../test-tools";

const lines = {
  kind: "expense", date_from: "2026-12-01", date_to: "2026-12-24", category_id: 1, without: [], without_payee: false, categories: null, accounts: null,
  changes_of: null, currency: null,
};
const chart = { title: "Net worth", kind: "lines" as const, is_signed: false, references: [], currency: "ILS", labels: ["December 2026"], series: [{ name: "Net worth", amounts: ["5000.00"] }] };
const page: Dashboard = {
  date: "2026-12-24", base_currency: "ILS", net_worth: "5000.00", change: "-120.00", assets: "6000.00", debts: "-1000.00", cash: "4000.00",
  investments: "0.00", long_term: "2000.00", estimates: ["net_worth", "long_term"], worth: chart, months: { ...chart, kind: "columns" },
  spending: [{ name: "Food", amount: "300.00", before: "250.00", lines }, { name: "Car", amount: "75.00", before: "0.00", lines }],
  budgets: [{
    name: "Food",
    period: { date_from: "2026-12-01", date_to: "2026-12-31", planned: "200.00", carried: "50.00", actual: "300.00", remaining: "-50.00", percent: 120, state: "over" },
  }],
  reconciliation: [{ account_id: 1, name: "Bank A", reason: "due", last: "2026-10-31" }],
  recent: [row({ payee: "Corner Shop" })], missing: ["There is no exchange rate for USD."], notes: [], earlier: [],
};
const household = {
  "GET /api/accounts": [account], "GET /api/categories": [category(1, "Food")], "GET /api/dashboard": page,
  "GET /api/schedules": { schedules: [], waiting: [], upcoming: [], unseen: [] },
};

test("everything at one glance", async () => {
  const { router } = show("/", {
    ...household,
    "GET /api/status": { ...status, backup: { last: null, new_entries: 3, is_due: false }, recurring: { waiting: 2, unseen: 0, soon: 0 } },
  });
  expect(await screen.findByRole("heading", { name: "Dashboard" })).toBeVisible();
  expect(router.state.location.pathname).toBe("/dashboard");
  expect(screen.getByText("-₪120.00 this month")).toBeVisible();
  expect(screen.getAllByLabelText(/^Estimated:/).map((mark) => mark.nextSibling?.textContent)).toEqual(["₪5,000.00", "₪2,000.00"]);
  expect(screen.getByText("These numbers are not complete").parentElement).toHaveTextContent("no exchange rate for USD");
  const tasks = within(screen.getByRole("heading", { name: "Needs your attention" }).parentElement ?? document.body).getAllByRole("link");
  expect(tasks.map((task) => [task.textContent, task.getAttribute("href")])).toEqual([
    ["2 recurring transactions wait for your approval", "/recurring"],
    ["Food: ₪300.00 of ₪250.00 spent, more than planned", "/budgets"],
    ["Bank A was not reconciled for a while, since 31/10/2026", "/reconciliation/1"],
    ["3 new entries, and no backup yet", "/backup"],
  ]);
  expect(within(screen.getByRole("table", { name: "Expenses this month" })).getByRole("row", { name: /^Food/ })).toHaveTextContent("Food₪300.00₪250.00");
  const [recent] = within(screen.getByRole("table", { name: "Recent transactions" })).getAllByRole("row");
  expect(recent).toHaveTextContent("05/01/2026Corner ShopFoodBank A-₪50.00");
});

test("a new entry from the first page", async () => {
  const { user } = show("/dashboard", household);
  await user.click(await screen.findByRole("button", { name: "New entry" }));
  expect(await screen.findByRole("dialog", { name: "New entry" })).toBeVisible();
});

test("without any account, it helps to begin", async () => {
  const { user } = show("/dashboard", { ...household, "GET /api/accounts": [] });
  await user.click(await screen.findByRole("button", { name: "New account" }));
  expect(await screen.findByRole("dialog", { name: "New account" })).toBeVisible();
});
