import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { BudgetLine, BudgetPeriod, BudgetState } from "../../api/client";
import { category, show, status } from "../../test-tools";
import { inOrder, largest, monthOf, periodAt } from "./lines";

const categories = [
  category(1, "Food"), category(2, "Groceries", { parent_id: 1 }), category(3, "Eating out", { parent_id: 1 }), category(4, "Car"),
  category(5, "Salary", { kind: "income" }),
];
const period = (month: number, more: Partial<BudgetPeriod> = {}): BudgetPeriod => ({
  ...monthOf(2025, month),
  planned: "100.00", carried: "0.00", actual: "0.00", remaining: "100.00", percent: 0, state: "ok", ...more,
});
const line = (id: number, category_id: number | null, more: Partial<BudgetLine> = {}): BudgetLine => ({
  id, version: 1, category_id, unit: "month", carry_forward: false, planned: "1200.00", actual: "0.00", is_exceeded: false,
  periods: Array.from({ length: 12 }, (_, place) => period(place + 1)), ...more,
});
const months = (...amounts: string[]) => Array.from({ length: 12 }, (_, place) => amounts[place] ?? "0.00");
const march = { actual: "95.00", carried: "20.00", remaining: "25.00", percent: 79 };
const food = line(7, 1, { periods: Array.from({ length: 12 }, (_, place) => period(place + 1, place === 2 ? march : {})), actual: "95.00" });
const state = (more: Partial<BudgetState> = {}): BudgetState => ({
  year: 2025, base_currency: "ILS", version: 4, currency_code: "ILS", alert_percent: 90, lines: [food], missing: 0, total: "130.00",
  unplanned: [{ category_id: 4, months: months("0.00", "0.00", "35.00"), total: "35.00" }],
  spending: [
    { category_id: 1, months: months("0.00", "0.00", "95.00"), total: "95.00" },
    { category_id: 4, months: months("0.00", "0.00", "35.00"), total: "35.00" },
  ],
  ...more,
});
const none = (year: number) => state({ year, version: null, currency_code: null, lines: [], unplanned: [], spending: [], total: "0.00" });
const household = {
  "GET /api/categories": categories, "GET /api/accounts": [], "GET /api/budgets": [{ year: 2025, currency_code: "ILS", lines: 1 }],
  "GET /api/budgets/2025": state(), "GET /api/budgets/2024": none(2024), "GET /api/budgets/2026": none(2026),
};
const march2025 = "/budgets?year=2025&month=3";

test("budgets in their order, and none counted twice", () => {
  const lines = [line(1, 4), line(2, 2), line(3, null), line(4, 1), line(5, 3)];
  expect(inOrder(lines, categories).map(({ name, isPart }) => [name, isPart])).toEqual([
    ["All expenses", false], ["Car", false], ["Food", false], ["Eating out", true], ["Groceries", true],
  ]);
  expect(largest(lines, categories).map(({ id }) => id)).toEqual([1, 4]);
  // Without a budget for food, its subcategories are the largest ones.
  expect(largest([line(2, 2), line(5, 3)], categories).map(({ id }) => id)).toEqual([2, 5]);
  expect(inOrder([line(2, 2)], categories)[0]?.name).toBe("Food: Groceries");
});

test("the period of a month", () => {
  const quarters = [1, 4, 7, 10].map((month) => period(month));
  expect([1, 3, 4, 12].map((month) => periodAt({ unit: "quarter", periods: quarters }, month)?.date_from)).toEqual([
    "2025-01-01", "2025-01-01", "2025-04-01", "2025-10-01",
  ]);
  expect(monthOf(2024, 2)).toEqual({ date_from: "2024-02-01", date_to: "2024-02-29" });
});

test("what is planned, and the entries behind what was spent", async () => {
  const { user } = show(march2025, {
    ...household, "GET /api/status": { ...status, budget_alerts: 2 },
    "GET /api/entry-lines": {
      currency: "ILS", count: 1, total: "95.00", missing: 0,
      lines: [{
        date: "2025-03-04", transaction_id: 8, account_id: 1, side: "Food: Groceries", payee: "Corner Shop", comment: null,
        currency_code: "ILS", amount: "95.00", value: "95.00",
      }],
    },
  });
  const table = await screen.findByRole("table", { name: "Budgets in March 2025" });
  const [, row] = within(table).getAllByRole("row");
  expect(row).toHaveTextContent(/₪120\.00\s*incl\. ₪20\.00\s*₪95\.00\s*₪25\.00\s*79%/);
  expect(screen.getByRole("link", { name: /^Budgets\s*2\s*used up, or nearly$/ })).toBeVisible();
  await user.click(within(table).getByRole("button", { name: "Food, March 2025: show the entries" }));
  const dialog = await screen.findByRole("dialog", { name: "Food, March 2025" });
  expect(await within(dialog).findByText("Corner Shop")).toBeVisible();
  expect(within(dialog).getByText("Food: Groceries")).toBeVisible();
  await user.keyboard("{Escape}");

  const without = screen.getByRole("table", { name: "Expenses without a budget" });
  expect(within(without).getByRole("row", { name: /Car/ })).toHaveTextContent("₪35.00");
  await user.selectOptions(screen.getByLabelText("Month"), "February");
  expect(await screen.findByRole("table", { name: "Budgets in February 2025" })).toBeVisible();
});

test("a budget for a category that has none", async () => {
  const { user, sent } = show(march2025, { ...household, "POST /api/budgets/2025/lines": { id: 9 } });
  await user.click(await screen.findByRole("button", { name: "Plan Car" }));
  const dialog = await screen.findByRole("dialog", { name: "New budget for 2025" });
  const choices = within(within(dialog).getByLabelText("For")).getAllByRole("option").map(({ textContent }) => textContent);
  expect(choices).toEqual(["All expenses together", "Car", "Food: Eating out", "Food: Groceries"]); // food has one, and a salary is no expense
  await user.type(within(dialog).getByLabelText("Amount in ILS"), "-5");
  await user.click(within(dialog).getByRole("button", { name: "Create" }));
  expect(await within(dialog).findByText("Type an amount without a minus sign.")).toBeVisible();
  await user.clear(within(dialog).getByLabelText("Amount in ILS"));
  await user.type(within(dialog).getByLabelText("Amount in ILS"), "1,250.5");
  await user.selectOptions(within(dialog).getByLabelText("Period"), "Quarterly");
  await user.click(within(dialog).getByLabelText("What is left over is added to the next quarter"));
  await user.click(within(dialog).getByLabelText("Another amount for each quarter"));
  const last = within(dialog).getByLabelText("Quarter 4");
  expect(last).toHaveValue("1,250.50");
  await user.clear(last);
  await user.click(within(dialog).getByRole("button", { name: "Create" }));
  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  expect(sent.at(-1)).toEqual({
    to: "POST /api/budgets/2025/lines",
    body: { category_id: 4, unit: "quarter", carry_forward: true, amounts: ["1250.50", "1250.50", "1250.50", "0.00"] },
  });
});

test("changing the limit for warnings, copying and deleting", async () => {
  const { user, sent } = show("/budgets?year=2026", {
    ...household, "POST /api/budgets/2026/copy": { count: 1 }, "PUT /api/budgets/2025": null, "DELETE /api/budget-lines/7": null,
  });
  await user.click(await screen.findByRole("button", { name: "Copy from another year ..." }));
  await user.click(within(await screen.findByRole("dialog", { name: "Copy budgets to 2026" })).getByRole("button", { name: "Copy" }));
  expect(await screen.findByText("One budget was copied.")).toBeVisible();
  expect(sent.at(-1)).toEqual({ to: "POST /api/budgets/2026/copy", body: { source_year: 2025 } });

  await user.click(screen.getByRole("button", { name: "Year: 2025" }));
  await user.click(await screen.findByRole("button", { name: "Actions for the budget of 2025" }));
  await user.click(await screen.findByRole("menuitem", { name: "Warnings ..." }));
  const limit = await screen.findByLabelText("Warn when this part of a budget is used, in percent");
  await user.clear(limit);
  await user.type(limit, "80{Enter}");
  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  expect(sent.at(-1)).toEqual({ to: "PUT /api/budgets/2025", body: { version: 4, alert_percent: 80 } });

  await user.click(screen.getByRole("button", { name: "Actions for Food" }));
  await user.click(await screen.findByRole("menuitem", { name: "Delete ..." }));
  await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: /^Delete/ }));
  await waitFor(() => { expect(sent.at(-1)?.to).toMatch(/^DELETE \/api\/budget-lines\/7/); });
});

test("a budget in another currency, and expenses without a rate", async () => {
  show(march2025, { ...household, "GET /api/budgets/2025": state({ base_currency: "USD", lines: [], missing: 2 }) });
  expect(await screen.findByText(/This budget is in ILS, but your base currency is USD now/)).toBeVisible();
  expect(screen.getByText(/2 expenses of 2025 have no exchange rate/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "New budget" })).toBeNull();
});

test("two years beside each other", async () => {
  const before = state({
    year: 2024, lines: [], total: "150.00", spending: [{ category_id: 1, months: months(), total: "150.00" }],
  });
  show("/budgets/compare?year=2025", { ...household, "GET /api/budgets/2024": before });
  const table = await screen.findByRole("table", { name: "2024 and 2025" });
  const rows = within(table).getAllByRole("row").slice(1).map(({ textContent }) => textContent);
  expect(rows).toEqual([
    "Carnone₪0.00none₪35.00+₪35.00",
    "Foodnone₪150.00₪1,200.00₪95.00-₪55.00",
    "All expensesnone₪150.00none₪130.00-₪20.00",
  ]);
});
