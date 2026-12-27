import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { Account, Row } from "../../api/client";
import { account, type Answers, category, later, list, payee, refusal, row, show } from "../../test-tools";

const other: Account = { ...account, id: 2, name: "Bank B" };
const card: Account = { ...account, id: 3, name: "Visa", account_type_id: 2 };
const dollars: Account = { ...account, id: 4, name: "Dollars", currency_code: "USD" };
const old: Account = { ...account, id: 5, name: "Old bank", is_archived: true };

const split = row({
  id: 12, transaction_id: 2, payee: "Corner Shop", payee_id: 1, amount: "-350.00", total: "-350.00",
  lines: [
    { category_id: 1, account_id: null, is_adjustment: false, amount: "-300.00", other_amount: null, comment: "Bread" },
    { category_id: 3, account_id: null, is_adjustment: false, amount: "-50.00", other_amount: null, comment: null },
  ],
});

async function open(rows: Row[] = [], more: Answers = {}) {
  const page = show("/accounts/1", {
    "GET /api/accounts": [account, other, card, dollars, old],
    "GET /api/categories": [category(1, "Food"), category(3, "Car"), category(4, "Salary", { kind: "income" })],
    "GET /api/payees": [payee(1, "Corner Shop")],
    "GET /api/accounts/1/register": list(rows),
    "GET /api/accounts/1/remembered": { amount: null, lines: [], category_ids: [] },
    "POST /api/transactions": { id: 20 },
    "PUT /api/transactions/2": null,
    ...more,
  });
  await screen.findByRole("grid");
  await waitFor(() => { expect(screen.getByLabelText("Date")).toHaveFocus(); });
  return { ...page, saved: () => page.sent.filter(({ to }) => !to.includes("/api/drafts/")) };
}

const dialog = () => within(screen.getByRole("dialog"));
const line = (what: "Category or account" | "Comment" | "Amount", number: number) => dialog().getByLabelText(`${what}, line ${number}`);
const remaining = () => dialog().getByText(/Remaining:/).textContent;
const save = () => dialog().getByRole("button", { name: "Save" });

test("what was typed in the row is divided in the window", async () => {
  const { user, saved } = await open();
  await user.keyboard("{Tab}{Tab}Corner Shop{Tab}{Escape}{Tab}{Tab}350{Control>}s{/Control}");
  expect(screen.getByRole("dialog", { name: "New entry" })).toBeVisible();
  expect(dialog().getByLabelText("Payee")).toHaveValue("Corner Shop");
  expect(dialog().getByLabelText("Withdrawal")).toHaveValue("350");
  expect(line("Category or account", 1)).toHaveFocus(); // the amount is already there
  await user.keyboard("food{Tab}Bread{Tab}300{Tab}");
  expect(remaining()).toBe("Remaining: 50.00");
  await user.click(line("Category or account", 2));
  await user.keyboard("car{Tab}{Tab}");
  expect(remaining()).toBe("Remaining: 0.00");
  expect(line("Amount", 2)).toHaveAttribute("placeholder", "50.00"); // it gets the rest
  await user.keyboard("{Enter}");
  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  expect(saved()).toEqual([{
    to: "POST /api/transactions",
    body: expect.objectContaining({
      account_id: 1, payee_id: null, payee_name: "Corner Shop", amount: "-350.00",
      lines: [
        { category_id: 1, account_id: null, is_adjustment: false, amount: "-300.00", other_amount: null, comment: "Bread" },
        { category_id: 3, account_id: null, is_adjustment: false, amount: "-50.00", other_amount: null, comment: "" },
      ],
    }) as object,
  }]);
  const next = within(screen.getByRole("row", { name: "New entry" }));
  expect(next.getByLabelText("Payee")).toHaveValue("");
  await waitFor(() => { expect(next.getByLabelText("Date")).toHaveFocus(); });
});

test("lines that do not add up are refused, and the sum can become the amount", async () => {
  const { user, saved } = await open([split]);
  await user.keyboard("{ArrowUp}{Enter}");
  expect(screen.getByRole("dialog", { name: "Edit entry" })).toBeVisible();
  await user.clear(line("Amount", 2));
  await user.type(line("Amount", 2), "49.99{Enter}");
  expect(dialog().getByRole("alert")).toHaveTextContent("The lines do not add up to the amount. 0.01 remain.");
  expect(remaining()).toBe("Remaining: 0.01");
  expect(saved()).toEqual([]);
  await user.click(dialog().getByRole("button", { name: "Use 349.99 as the amount" }));
  expect(remaining()).toBe("Remaining: 0.00");
  expect(dialog().getByRole("alert")).toBeEmptyDOMElement();
  await user.click(save());
  await waitFor(() => { expect(saved()).toHaveLength(1); });
  expect(saved()[0]).toMatchObject({
    to: "PUT /api/transactions/2", body: { amount: "-349.99", lines: [{ amount: "-300.00" }, { amount: "-49.99" }], version: 1 },
  });
});

test("a line can be removed, and the last one gets everything", async () => {
  const { user, saved } = await open([split]);
  await user.keyboard("{ArrowUp}{Enter}");
  await user.click(dialog().getByRole("button", { name: "Remove line 2" }));
  expect(remaining()).toBe("Remaining: 50.00");
  await user.clear(line("Amount", 1));
  expect(remaining()).toBe("Remaining: 0.00");
  await user.click(save());
  await waitFor(() => { expect(saved()).toHaveLength(1); });
  expect(saved()[0]?.body).toMatchObject({ amount: "-350.00", lines: [{ category_id: 1, amount: "-350.00", comment: null }], comment: "Bread" });
});

test("mistakes are explained for each line", async () => {
  const { user } = await open([split]);
  await user.keyboard("{ArrowUp}{Enter}");
  await user.clear(line("Category or account", 1));
  await user.type(line("Category or account", 1), "Fod{Escape}");
  await user.clear(line("Amount", 2));
  await user.type(line("Amount", 2), "x{Enter}");
  expect(dialog().getAllByText(/^Line \d/).map(({ textContent }) => textContent)).toEqual([
    expect.stringContaining("Line 1: There is no category or account with the name") as string,
    expect.stringContaining("Line 2: ") as string,
  ]);
  expect(line("Category or account", 1)).toBeInvalid();
  expect(line("Category or account", 1)).toHaveFocus();
});

test("an entry can be moved to another account, whose words are used", async () => {
  const moved = { ...split, entered_in: 1 };
  const { user, saved } = await open([moved]);
  await user.keyboard("{ArrowUp}{Enter}");
  const accounts = within(dialog().getByLabelText("Account")).getAllByRole("option").map(({ textContent }) => textContent);
  expect(accounts).toEqual(["Bank A (ILS)", "Bank B (ILS)", "Visa (ILS)", "Dollars (USD)"]); // not the archived one
  await user.selectOptions(dialog().getByLabelText("Account"), "Visa (ILS)");
  expect(dialog().getByLabelText("Charge")).toHaveValue("350.00");
  await user.click(save());
  await waitFor(() => { expect(saved()).toHaveLength(1); });
  expect(saved()[0]?.body).toMatchObject({ account_id: 3, amount: "-350.00" });
  expect(await screen.findByText('The entry is now in "\u2068Visa\u2069".')).toBeVisible();
});

test("an amount in another currency is not taken over silently", async () => {
  const { user, saved } = await open([split]);
  await user.keyboard("{ArrowUp}{Enter}");
  await user.selectOptions(dialog().getByLabelText("Account"), "Dollars (USD)");
  await user.clear(dialog().getByLabelText("Withdrawal"));
  await user.type(dialog().getByLabelText("Withdrawal"), "₪350{Enter}");
  expect(dialog().getByLabelText("Withdrawal")).toHaveAccessibleDescription(/because this amount is in USD/);
  expect(saved()).toEqual([]);
});

test("closing the window keeps what was typed in the row", async () => {
  const { user } = await open();
  await user.keyboard("{Tab}{Tab}Shop{Control>}s{/Control}");
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull(); // nothing would be lost
  const next = within(screen.getByRole("row", { name: "New entry" }));
  expect(next.getByLabelText("Payee")).toHaveValue("Shop");
  await user.keyboard("{Control>}s{/Control}");
  await user.type(dialog().getByLabelText("Comment"), "New{Escape}");
  expect(screen.getByRole("dialog", { name: "Discard the changes?" })).toBeVisible();
  await user.keyboard("{Enter}");
  expect(dialog().getByLabelText("Comment")).toHaveValue("New");
});

test("what is typed in the window while it is saved does not look as if it was saved too", async () => {
  const { promise, arrive } = later({ id: 20 });
  const { user, saved } = await open([], { "POST /api/transactions": () => promise });
  await user.keyboard("{Tab}{Tab}Shop{Tab}food{Tab}{Tab}5{Control>}s{/Control}{Enter}");
  await waitFor(() => { expect(saved()).toHaveLength(1); });
  await user.type(dialog().getByLabelText("Comment"), "late");
  expect(dialog().getByLabelText("Comment")).toHaveValue("");
  arrive();
  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
});

test("a refusal is shown in the window, and nothing is lost", async () => {
  const refused = { code: "x", title: "The date is before the opening date.", advice: "Correct it.", field: "date" };
  const { user } = await open([split], { "PUT /api/transactions/2": () => refusal(422, refused) });
  await user.keyboard("{ArrowUp}{Enter}");
  await user.type(dialog().getByLabelText("Comment"), "New{Enter}");
  await waitFor(() => { expect(dialog().getByLabelText("Date")).toBeInvalid(); });
  expect(dialog().getByLabelText("Date")).toHaveAccessibleDescription("The date is before the opening date. Correct it.");
  expect(dialog().getByLabelText("Comment")).toHaveValue("New");
});

test("a simple entry opens in the window too, and a mistake in a hidden column", async () => {
  const columns = { order: ["date", "payee", "outgoing", "incoming", "balance"], hidden: ["category", "transfer_account"], widths: {} };
  const { user } = await open([], { "GET /api/accounts/1/columns": columns });
  await user.keyboard("{Tab}Shop{Tab}5{Enter}");
  expect(screen.getByRole("dialog", { name: "New entry" })).toBeVisible();
  expect(line("Category or account", 1)).toHaveFocus();
  expect(dialog().getByText("Line 1: Choose a category, or an account for a transfer.")).toBeVisible();
});

const dollarRate = { from_currency: "USD", to_currency: "ILS", rate: "3.6500", date: "2026-01-02", source: "bank_of_israel", is_old: false };

test("an exchange that is typed in the row asks for the second amount in the window", async () => {
  const { user, saved } = await open([], {
    "GET /api/rates/proposal": (asked: unknown) => ({
      rate: dollarRate, value: (asked as { amount?: string }).amount === "3650.00" ? "1000.00" : null,
    }),
  });
  await user.keyboard("{Tab}{Tab}{Tab}doll{Tab}{Tab}3650{Enter}");
  expect(screen.getByRole("dialog", { name: "New entry" })).toBeVisible();
  const second = dialog().getByLabelText("Amount in USD, line 1");
  expect(second).toHaveFocus();
  expect(dialog().getByText("Line 1: Enter the amount in USD.")).toBeVisible();
  expect(await dialog().findByRole("button", { name: "About 1,000.00" })).toBeVisible();
  expect(dialog().getByText("with the rate of 02/01/2026")).toBeVisible();
  await user.keyboard("995");
  expect(dialog().getByText("1 USD = 3.668342 ILS")).toBeVisible();
  expect(dialog().queryByLabelText("Paid in")).toBeNull();
  await user.keyboard("{Enter}");
  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  expect(saved()).toEqual([{
    to: "POST /api/transactions",
    body: expect.objectContaining({
      amount: "-3650.00", lines: [{ category_id: null, account_id: 4, is_adjustment: false, amount: "-3650.00", other_amount: "-995.00", comment: null }],
    }) as unknown,
  }]);
});

test("a purchase abroad shows the rate of the bank", async () => {
  const { user, saved } = await open();
  await user.keyboard("{Tab}{Tab}{Tab}food{Tab}{Tab}365{Control>}s{/Control}");
  await user.selectOptions(dialog().getByLabelText("Paid in"), "USD - US dollar");
  await user.type(dialog().getByLabelText("Amount in USD"), "100");
  expect(dialog().getByText("1 USD = 3.6500 ILS")).toBeVisible();
  await user.keyboard("{Enter}");
  await waitFor(() => { expect(saved()).toHaveLength(1); });
  expect(saved()[0]?.body).toMatchObject({ amount: "-365.00", original_currency: "USD", original_amount: "-100.00", rate: null });
});

/** An entry in a dollar account, whose value in shekels needs a rate. */
async function openDollars(proposal: object | null, rows: Row[] = []) {
  const page = await open([], {
    "GET /api/accounts/4/register": list(rows), "GET /api/accounts/4/columns": null,
    "GET /api/rates/proposal": { rate: proposal, value: null },
  });
  await page.router.navigate("/accounts/4");
  await waitFor(() => { expect(screen.getByRole("columnheader", { name: /Exchange rate/ })).toBeVisible(); });
  await waitFor(() => { expect(screen.getByLabelText("Date")).toHaveFocus(); });
  return page;
}
const rateField = () => dialog().getByLabelText("Exchange rate, 1 USD in ILS");

test("the stored rate of the day is used without a word, and another one can be typed", async () => {
  const { user, saved } = await openDollars(dollarRate);
  await user.keyboard("{Tab}{Tab}{Tab}food{Tab}{Tab}5{Control>}s{/Control}");
  await waitFor(() => { expect(rateField()).toHaveAttribute("placeholder", "3.6500"); });
  expect(rateField()).toHaveAccessibleDescription("Bank of Israel, 02/01/2026");
  await user.type(rateField(), "3.7{Enter}");
  await waitFor(() => { expect(saved()).toHaveLength(1); });
  expect(saved()[0]?.body).toMatchObject({ account_id: 4, amount: "-5.00", rate: "3.7" });
});

test("an old rate is only used if the user agrees", async () => {
  const { user, saved } = await openDollars({ ...dollarRate, date: "2025-11-30", is_old: true });
  await user.keyboard("{Tab}{Tab}{Tab}food{Tab}{Tab}5{Control>}s{/Control}");
  expect(await dialog().findByText(/The newest rate is from 30\/11\/2025/)).toBeVisible();
  expect(rateField()).toHaveValue("");
  await user.click(dialog().getByRole("button", { name: "Use 3.6500" }));
  expect(rateField()).toHaveValue("3.6500");
  await user.click(save());
  await waitFor(() => { expect(saved()).toHaveLength(1); });
  expect(saved()[0]?.body).toMatchObject({ rate: "3.6500" });
});

test("without any rate, the entry can be saved, and the register says what is missing", async () => {
  const missing = row({ entered_in: 4, currency_code: "USD", rate_is_missing: true });
  const { user } = await openDollars(null, [missing]);
  expect(await screen.findByRole("gridcell", { name: "missing" })).toBeVisible();
  await user.keyboard("{Control>}s{/Control}");
  expect(await dialog().findByText(/No rate is known for this day/)).toBeVisible();
});
