import { screen, waitFor, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { Report, ReportCell, ReportName } from "../../api/client";
import { account, bank, cards, category, refusal, show } from "../../test-tools";
import { daysOf } from "./choices";

const reports: ReportName[] = [
  { name: "net-worth", title: "Net worth", follows: ["date_from", "step", "accounts", "currency"] },
  { name: "expenses", title: "Expenses by category", follows: ["date_from", "step", "accounts", "categories", "currency", "compare"] },
  { name: "budget", title: "Budget and expenses", follows: [] },
  { name: "allocation", title: "Allocation of assets", follows: ["accounts", "currency"] },
];
const cell = (text: string | null, more: Partial<ReportCell> = {}): ReportCell => ({ text, lines: null, link: null, is_estimate: false, ...more });
const lines = {
  kind: "expense", date_from: "2026-01-01", date_to: "2026-12-24", category_id: 1, without: [], without_payee: false, categories: null, accounts: [1, 2],
  changes_of: null, currency: null,
};
const expenses: Report = {
  title: "Expenses", period: "01/01/2026 to 24/12/2026", currency: "ILS", choices: [],
  figures: [{ name: "Expenses", kind: "money", text: "1234.50", is_estimate: false }, { name: "Savings rate", kind: "percent", text: "12.5", is_estimate: false },
    { name: "Gain", kind: "money", text: null, is_estimate: false }, { name: "Value", kind: "money", text: "7.00", is_estimate: true },
  ],
  charts: [{ title: "The largest categories", kind: "bars", currency: "ILS", is_signed: false, references: [], labels: ["Food"], series: [{ name: "Expenses", amounts: ["1234.50"] }] }],
  tables: [{
    title: "By category", is_list: false,
    columns: [
      { title: "Category", kind: "text", currency: null }, { title: "Amount", kind: "money", currency: "ILS" }, { title: "Share", kind: "percent", currency: null },
      { title: "Cost", kind: "money", currency: null }, { title: "Date", kind: "date", currency: null }, { title: "Quantity", kind: "number", currency: null },
    ],
    rows: [
      { level: 0, is_sum: false, currency: "USD", cells: [cell("Food", { link: "/accounts/1" }), cell("1234.50", { lines }), cell("100.0"), cell("10.00", { is_estimate: true }), cell("2026-02-03"), cell("1000.5")] },
      { level: 1, is_sum: false, currency: null, cells: [cell("Groceries"), cell("0.00", { lines }), cell(""), cell(null), cell("Together"), cell("")] },
    ],
  }],
  missing: ["One expense has no exchange rate, and is not in the numbers."], notes: ["Something to know."],
};
const household = {
  "GET /api/accounts": [account, { ...account, id: 2, name: "Card", account_type_id: 2, currency_code: "USD" }],
  "GET /api/account-types": [bank, cards],
  "GET /api/categories": [category(1, "Food"), category(2, "Groceries", { parent_id: 1 }), category(3, "Salary", { kind: "income" })],
  "GET /api/reports": reports, "GET /api/reports/expenses": expenses, "GET /api/reports/net-worth": { ...expenses, title: "Net worth" },
  "GET /api/reports/budget": { ...expenses, missing: [], notes: [], charts: [], tables: [] }, "GET /api/reports/allocation": expenses,
};

test("the days of each period", () => {
  const on = (now: string) => (["month", "last-month", "quarter", "last-quarter", "year", "last-year", "12-months", "5-years", "all"] as const)
    .map((period) => { const { from, to } = daysOf(period, now); return `${from ?? ""} ${to}`; });
  expect(on("2026-05-31")).toEqual([
    "2026-05-01 2026-05-31", "2026-04-01 2026-04-30", "2026-04-01 2026-05-31", "2026-01-01 2026-03-31", "2026-01-01 2026-05-31", "2025-01-01 2025-12-31",
    "2025-06-01 2026-05-31", "2022-01-01 2026-05-31", " 2026-05-31",
  ]);
  expect(on("2024-01-15").slice(0, 4)).toEqual(["2024-01-01 2024-01-15", "2023-12-01 2023-12-31", "2024-01-01 2024-01-15", "2023-10-01 2023-12-31"]);
  expect(daysOf("last-month", "2024-03-01")).toEqual({ from: "2024-02-01", to: "2024-02-29" });
});

test("a report with everything that it can consist of, and the entries behind a number", async () => {
  const { user, asked } = show("/reports/expenses", {
    ...household,
    "GET /api/entry-lines": {
      currency: "ILS", count: 1, total: "1234.50", missing: 0,
      lines: [{
        date: "2026-03-04", transaction_id: 8, account_id: 1, side: "Food: Groceries", payee: "Corner Shop", comment: null,
        currency_code: "ILS", amount: "1234.50", value: "1234.50",
      }],
    },
  });
  const table = await screen.findByRole("table", { name: "By category" });
  const [, food, groceries] = within(table).getAllByRole("row");
  expect(food).toHaveTextContent("Food₪1,234.50100.0%est.$10.0003/02/20261,000.5");
  expect(groceries).toHaveTextContent("Groceries0.00unknownTogether");
  expect(within(table).getByRole("link", { name: "Food" })).toHaveAttribute("href", "/accounts/1");
  expect(screen.getByText("Savings rate").nextSibling).toHaveTextContent("12.5%");
  expect(screen.getByText("Gain").nextSibling).toHaveTextContent("unknown");
  expect(screen.getByText("Value").nextSibling).toHaveTextContent("est.₪7.00");
  expect(screen.getByText("This report is not complete").parentElement).toHaveTextContent("One expense has no exchange rate");
  expect(screen.getByText("Something to know.")).toBeVisible();

  await user.click(within(table).getByRole("button", { name: "Food, Amount: show the entries" }));
  const dialog = await screen.findByRole("dialog", { name: "Food, Amount" });
  expect(await within(dialog).findByRole("row", { name: /Corner Shop.*Food: Groceries.*Bank A/ })).toBeVisible();
  expect(asked).toContain("/api/entry-lines?kind=expense&date_from=2026-01-01&date_to=2026-12-24&category_id=1&without_payee=false&accounts=1&accounts=2");
});

test("the choices are in the address, and stay for the next report", async () => {
  const { user, router, asked } = show("/reports", household);
  expect(await screen.findByRole("heading", { name: /^Net worth/ })).toBeVisible();
  expect(router.state.location.pathname).toBe("/reports/net-worth");
  expect(screen.queryByLabelText("Compare with")).toBeNull(); // the net worth cannot be compared
  await user.selectOptions(screen.getByLabelText("Period"), "Last year");
  await user.selectOptions(screen.getByLabelText("Currency"), "Only USD");
  await user.click(screen.getByRole("button", { name: "Accounts: All accounts" }));
  await user.click(screen.getByRole("menuitemcheckbox", { name: "Bank A" }));
  await user.click(screen.getByRole("menuitemcheckbox", { name: "Card" })); // it is still open
  await user.keyboard("{Escape}");
  expect(screen.getByRole("button", { name: "Accounts: 2 accounts" })).toBeVisible();
  await user.click(screen.getByRole("link", { name: "Expenses by category" }));
  await user.click(await screen.findByRole("button", { name: "Categories: All categories" }));
  expect(screen.queryByRole("menuitemcheckbox", { name: "Salary" })).toBeNull(); // it is no expense
  await user.click(screen.getByRole("menuitemcheckbox", { name: "Groceries" }));
  await user.keyboard("{Escape}");
  await user.selectOptions(screen.getByLabelText("Compare with"), "With the same period last year");
  const year = new Date().getFullYear() - 1;
  await waitFor(() => {
    expect(asked.at(-1)).toBe(
      `/api/reports/expenses?date_from=${year}-01-01&date_to=${year}-12-31&accounts=1&accounts=2&categories=2&currency=USD&compare=year`,
    );
  });
});

test("other dates", async () => {
  const { user, asked, router } = show("/reports/expenses?period=custom&from=2026-02-01&to=2026-02-28", {
    ...household,
    "GET /api/reports/expenses": (content: unknown) =>
      (content as { date_from: string }).date_from > "2026-02-28" ? refusal(422, { code: "wrong_period", title: "The first day is after the last day.", advice: "" }) : expenses,
  });
  const first = await screen.findByLabelText("First day");
  expect(first).toHaveValue("01/02/2026");
  await user.clear(first);
  await user.type(first, "15/02/202"); // not yet a date
  expect(asked.at(-1)).toContain("date_from=2026-02-01");
  await user.type(first, "6");
  await waitFor(() => { expect(asked.at(-1)).toContain("date_from=2026-02-15&date_to=2026-02-28"); });
  await user.clear(first);
  await user.type(first, "15/03/2026");
  expect(await screen.findByRole("alert")).toHaveTextContent("The first day is after the last day.");
  await router.navigate("/reports/allocation?period=custom&from=2026-02-01&to=2026-02-28");
  expect(await screen.findByLabelText("Day")).toHaveValue("28/02/2026");
});

test("a budget has whole years", async () => {
  const { user, asked } = show("/reports/budget", household);
  const year = new Date().getFullYear();
  await user.click(await screen.findByRole("button", { name: `Year: ${year - 1}` }));
  await waitFor(() => { expect(asked.at(-1)).toBe(`/api/reports/budget?date_from=${year - 1}-01-01&date_to=${year - 1}-12-31`); });
});

test("export", async () => {
  const names: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { names.push(this.download); });
  Object.assign(URL, { createObjectURL: () => "blob:1", revokeObjectURL: () => undefined });
  const { user, asked } = show("/reports/expenses?period=custom&from=2026-02-01&to=2026-02-28", { ...household, "GET /api/reports/expenses/file": {} });
  await user.click(await screen.findByRole("button", { name: "Export to Excel" }));
  await waitFor(() => { expect(names).toEqual(["expenses-2026-02-28.xlsx"]); });
  expect(asked).toContain("/api/reports/expenses/file?date_from=2026-02-01&date_to=2026-02-28&format=xlsx");
  vi.restoreAllMocks();
});

const flows: Report = {
  title: "Income and expenses", period: "01/11/2026 to 25/12/2026", currency: "ILS", choices: [], figures: [], missing: [], notes: [],
  charts: [
    {
      title: "Income and expenses", view: "By month", kind: "columns", currency: "ILS", labels: ["November 2026", "December 2026"], is_signed: false, current: 1,
      references: [{ name: "Upper reference", amount: "9500.00" }, { name: "Average expenses", amount: "7000.00" }],
      series: [{ name: "Income", amounts: ["9000.00", "9000.00"] }, { name: "Expenses", amounts: ["7000.00", "3000.00"] }],
    },
    {
      title: "Income and expenses", view: "Net income", kind: "columns", currency: "ILS", labels: ["November 2026", "December 2026"], is_signed: true, current: 1,
      references: [], series: [{ name: "Net income", amounts: ["2000.00", "-1.00"] }],
    },
  ],
  tables: [{
    title: "Expenses", is_list: true,
    columns: [{ title: "Category", kind: "text", currency: null }, { title: "Amount", kind: "money", currency: "ILS" }],
    rows: [
      { level: 0, is_sum: false, currency: null, cells: [cell("Food"), cell("1000.00")] },
      { level: 1, is_sum: false, currency: null, cells: [cell("Groceries"), cell("90.00")] },
      { level: 1, is_sum: false, currency: null, cells: [cell("Restaurants"), cell("910.00")] },
      { level: 0, is_sum: false, currency: null, cells: [cell("Car"), cell("20000.00")] },
      { level: 0, is_sum: false, currency: null, cells: [cell("Gifts"), cell("-9.00")] },
      { level: 0, is_sum: true, currency: null, cells: [cell("Together"), cell("20991.00")] },
    ],
  }],
};
const withFlows = {
  ...household,
  "GET /api/reports": [...reports, { name: "income-expenses", title: "Income and expenses", follows: ["date_from", "step", "accounts", "categories", "currency", "compare"] }],
  "GET /api/reports/income-expenses": flows,
  "GET /api/settings": { base_currency: "ILS", reference_lines: true, upper_reference: "9500.00", lower_reference: "" },
};

test("the views of a chart, its lines for orientation, and the month that is not over", async () => {
  const { user, sent } = show("/reports/income-expenses", { ...withFlows, "PUT /api/settings": null });
  expect(await screen.findByText("Upper reference ₪9,500.00", { selector: "li" })).toBeVisible();
  expect(screen.getByText("Average expenses ₪7,000.00", { selector: "li" })).toBeVisible();
  expect(screen.getByText("December 2026 is not over yet")).toBeVisible();

  await user.click(screen.getByRole("button", { name: "Reference lines ..." }));
  const dialog = screen.getByRole("dialog", { name: "Reference lines" });
  expect(within(dialog).getByLabelText(/^Upper line/)).toHaveValue("9,500.00");
  await user.type(within(dialog).getByLabelText(/^Lower line/), "6,500");
  await user.clear(within(dialog).getByLabelText(/^Upper line/));
  await user.click(within(dialog).getByRole("button", { name: "Save" }));
  await waitFor(() => {
    expect(sent.at(-1)?.body).toEqual({ reference_lines: true, upper_reference: "", lower_reference: "6500.00" });
  });

  await user.click(await screen.findByRole("button", { name: "Net income" }));
  expect(screen.getByRole("button", { name: "Net income" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByText("Above zero")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Reference lines ..." })).toBeNull();
});

test("a list is sorted with its parts, and they can be hidden", async () => {
  const { user } = show("/reports/income-expenses", withFlows);
  const table = await screen.findByRole("table", { name: "Expenses" });
  const names = () => within(table).getAllByRole("row").slice(1).map((one) => one.firstChild?.textContent);
  expect(names()).toEqual(["Food", "Groceries", "Restaurants", "Car", "Gifts", "Together"]);
  const byAmount = within(table).getByRole("button", { name: "Amount" });
  await user.click(byAmount); // of amounts, the largest come first
  expect(names()).toEqual(["Car", "Food", "Restaurants", "Groceries", "Gifts", "Together"]);
  await user.click(byAmount);
  expect(names()).toEqual(["Gifts", "Food", "Groceries", "Restaurants", "Car", "Together"]);
  await user.click(byAmount);
  await user.click(within(table).getByRole("button", { name: "Category" }));
  expect(names()).toEqual(["Car", "Food", "Groceries", "Restaurants", "Gifts", "Together"]);
  await user.click(within(table).getByRole("button", { name: "Subcategories of Food" }));
  expect(names()).toEqual(["Car", "Food", "Gifts", "Together"]);
  await user.click(screen.getByRole("button", { name: "Expand all" }));
  expect(names()).toHaveLength(6);
  await user.click(screen.getByRole("button", { name: "Collapse all" }));
  expect(names()).toHaveLength(4);
});

test("a comparison with other dates, and the search for a payee", async () => {
  const { user, asked, router } = show("/reports/payees?period=last-quarter", {
    ...household, "GET /api/reports/payees": expenses,
    "GET /api/reports": [...reports, { name: "payees", title: "Payees", follows: ["date_from", "accounts", "compare", "search"] }],
  });
  await user.selectOptions(await screen.findByLabelText("Compare with"), "With other dates");
  const first = await screen.findByLabelText("First day of the other time");
  await user.clear(first);
  await user.type(first, "15/02/2025");
  await waitFor(() => { expect(asked.at(-1)).toContain("compare=custom&compare_from=2025-02-15&compare_to="); });
  await user.type(screen.getByLabelText("Search a payee"), "corner");
  await waitFor(() => { expect(asked.at(-1)).toMatch(/&search=corner$/); });
  expect(router.state.location.search).not.toContain("corner"); // browsers keep a history of addresses
});

test("a report that does not exist", async () => {
  show("/reports/nothing", household);
  expect(await screen.findByRole("heading", { name: /not found|does not exist|no such page/i })).toBeVisible();
});
