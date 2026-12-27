import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { account, list, refusal, row, show } from "../../test-tools";

const button = (name: string | RegExp) => screen.findByRole("button", { name });
const rate = (id: number, date: string, more: object = {}) => ({
  id, from_currency: "USD", to_currency: "ILS", date, rate: "3.6512", source: "bank_of_israel", ...more,
});
const dollarRate = { from_currency: "USD", to_currency: "ILS", rate: "3.6500", date: "2026-01-02", source: "manual", is_old: false };
const dollars = { ...account, id: 2, name: "Dollars", currency_code: "USD", balance: "10.00", base_balance: "36.50", base_rate: dollarRate };

test("a rate is typed for a pair of currencies and a day", async () => {
  const { user, sent } = show("/settings", { "PUT /api/rates": { id: 1 } });
  expect(await screen.findByText(/No rates are stored yet/)).toBeVisible();
  await user.click(await button("New rate"));
  expect(screen.getByLabelText("Currencies")).toHaveDisplayValue("1 USD in ILS");
  await user.clear(screen.getByLabelText("Date"));
  await user.type(screen.getByLabelText("Date"), "5/1/2026");
  await user.type(screen.getByLabelText("Rate, 1 USD in ILS"), "3,65{Enter}");
  expect(screen.getByLabelText("Rate, 1 USD in ILS")).toHaveAccessibleDescription(/with a point/);
  await user.clear(screen.getByLabelText("Rate, 1 USD in ILS"));
  await user.type(screen.getByLabelText("Rate, 1 USD in ILS"), "3.65{Enter}");
  expect(await screen.findByText("The rate was stored.")).toBeVisible();
  expect(sent).toEqual([{
    to: "PUT /api/rates", body: { from_currency: "USD", to_currency: "ILS", date: "2026-01-05", rate: "3.65" },
  }]);
});

test("stored rates show their source, and can be corrected and deleted", async () => {
  const rates = [rate(2, "2026-01-05", { source: "manual" }), rate(1, "2026-01-02")];
  const { user, sent } = show("/settings", {
    "GET /api/rates": { count: 40, rates }, "PUT /api/rates": { id: 1 }, "DELETE /api/rates/2": null,
  });
  expect(await screen.findByRole("row", { name: /02\/01\/2026 1 USD in ILS 3.6512 Bank of Israel/ })).toBeVisible();
  expect(screen.getByRole("row", { name: /05\/01\/2026 1 USD in ILS 3.6512 typed/ })).toBeVisible();
  expect(screen.getByText("The latest 2 of 40 rates.")).toBeVisible();
  await user.click(await button("Actions for USD in ILS on 02/01/2026"));
  await user.click(screen.getByRole("menuitem", { name: "Edit ..." }));
  const field = screen.getByLabelText("Rate, 1 USD in ILS");
  await user.clear(field);
  await user.type(field, "3.7{Enter}");
  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  await user.click(await button("Actions for USD in ILS on 05/01/2026"));
  await user.click(screen.getByRole("menuitem", { name: "Delete ..." }));
  await user.click(await button("Delete"));
  expect(await screen.findByText("The rate was deleted.")).toBeVisible();
  expect(sent).toEqual([
    { to: "PUT /api/rates", body: { from_currency: "USD", to_currency: "ILS", date: "2026-01-02", rate: "3.7" } },
    { to: "DELETE /api/rates/2", body: null },
  ]);
});

test("rates are only downloaded on request, and a missing connection is explained", async () => {
  const offline = { code: "offline", title: "The exchange rates could not be downloaded.", advice: "Check the internet.", details: [], field: null };
  const { user, sent, answers } = show("/settings", { "POST /api/rates/download": () => refusal(502, offline) });
  await user.click(await button("Get rates"));
  expect(sent).toEqual([]);
  const dialog = within(screen.getByRole("dialog"));
  await user.clear(dialog.getByLabelText("From"));
  await user.type(dialog.getByLabelText("From"), "1/1/2026");
  await user.clear(dialog.getByLabelText("To"));
  await user.type(dialog.getByLabelText("To"), "5/1/2026{Enter}");
  expect(await dialog.findByText("Check the internet.")).toBeVisible();
  answers["POST /api/rates/download"] = { added: 12, kept: 1 };
  await user.click(dialog.getByRole("button", { name: "Get rates" }));
  expect(await screen.findByText("12 rates were stored. 1 rate that you typed was kept.")).toBeVisible();
  expect(sent.at(-1)).toEqual({ to: "POST /api/rates/download", body: { date_from: "2026-01-01", date_to: "2026-01-05" } });
});

test("entries without a rate are listed, get a stored one on request, and can be shown", async () => {
  const missing = [{ currency: "USD", count: 2, date_from: "2026-01-05", date_to: "2026-02-07" }];
  const asked: unknown[] = [];
  const { user, sent } = show("/settings", {
    "GET /api/accounts": [account],
    "GET /api/rates/missing": { count: 5, missing },
    "POST /api/rates/missing": { count: 5, missing },
    "GET /api/transactions": (query: unknown) => {
      asked.push(query);
      return list([row({ rate_is_missing: true })])(query);
    },
  });
  expect(await screen.findByText(/5 entries have no exchange rate/)).toBeVisible();
  expect(screen.getByText("USD: 2 entries from 05/01/2026 to 07/02/2026")).toBeVisible();
  await user.click(await button("Get the missing rates ..."));
  expect(screen.getByLabelText("From")).toHaveValue("29/12/2025"); // a rate is good for a week
  expect(screen.getByLabelText("To")).toHaveValue("07/02/2026");
  await user.keyboard("{Escape}");
  await user.click(await button("Use the stored rates"));
  expect(await screen.findByText("3 entries have a rate now.")).toBeVisible();
  expect(sent).toEqual([{ to: "POST /api/rates/missing", body: null }]);
  await user.click(await button("Show the entries"));
  expect(await screen.findByLabelText("Only without an exchange rate")).toBeChecked();
  await waitFor(() => { expect(asked.at(-1)).toMatchObject({ rate_is_missing: "true" }); });
  expect(await screen.findByRole("gridcell", { name: "missing" })).toBeVisible();
});

test("before the base currency is changed, the user sees which rates are missing", async () => {
  const missing = [{ currency: "ILS", count: 1, date_from: "2026-01-05", date_to: "2026-01-05" }];
  const { user, sent } = show("/settings", {
    "GET /api/settings/base-currency/preview": { count: 7, missing }, "PUT /api/settings/base-currency": { count: 7, missing },
  });
  await user.click(await button("Change ..."));
  await user.selectOptions(screen.getByLabelText("New base currency"), "USD - US dollar");
  expect(await screen.findByText("ILS: 1 entry on 05/01/2026")).toBeVisible();
  expect(sent).toEqual([]);
  await user.click(await button("Change"));
  expect(await screen.findByText("The base currency is now USD.")).toBeVisible();
  expect(sent).toEqual([{ to: "PUT /api/settings/base-currency", body: { currency: "USD" } }]);
});

test("totals are in the base currency, and say what is missing in them", async () => {
  const euros = { ...account, id: 3, name: "Euros", currency_code: "EUR", balance: "7.00", base_balance: null };
  show("/accounts", { "GET /api/accounts": [{ ...account, balance: "100.00", base_balance: "100.00" }, dollars, euros] });
  const table = within(await screen.findByRole("table"));
  expect(table.getByRole("row", { name: /^Dollars/ })).toHaveTextContent("$10.00₪36.50");
  expect(table.getByTitle("1 USD = 3.6500 ILS (typed, 02/01/2026)")).toBeVisible();
  expect(table.getByRole("row", { name: /^Euros/ })).toHaveTextContent("€7.00no rate");
  const total = table.getByRole("row", { name: /^Total/ });
  expect(total).toHaveTextContent("₪136.50");
  expect(within(total).getByRole("img", { name: /There is no exchange rate for .Euros. \(EUR\)|no exchange rate for ".*Euros.*" \(EUR\)/ })).toBeVisible();
  expect(screen.getByText(/The totals are not complete/)).toHaveTextContent("for EUR");
  const sidebar = within(screen.getByRole("navigation", { name: "Accounts with balances" }));
  expect(sidebar.getAllByRole("img", { name: /Not complete/ })).toHaveLength(2); // of the group and of everything
});

test("a total with an old rate says so", async () => {
  show("/accounts", { "GET /api/accounts": [{ ...dollars, base_rate: { ...dollarRate, is_old: true } }] });
  const total = await screen.findByRole("row", { name: /^Total/ });
  expect(within(total).getByRole("img", { name: "Calculated with an old exchange rate, of 02/01/2026." })).toBeVisible();
});

test("an opening balance in a foreign currency can have its own rate", async () => {
  const { user, sent } = show("/accounts", { "POST /api/accounts": { id: 9 }, "GET /api/rates/proposal": { rate: null, value: null } });
  await user.click(await button("New account"));
  await user.type(screen.getByLabelText("Name"), "Dollars");
  await user.selectOptions(screen.getByLabelText("Currency"), "USD - US dollar");
  expect(screen.queryByLabelText(/Exchange rate/)).toBeNull(); // nothing is worth nothing
  await user.clear(screen.getByLabelText("Opening balance"));
  await user.type(screen.getByLabelText("Opening balance"), "100");
  await user.type(screen.getByLabelText("Exchange rate, 1 USD in ILS"), "3.65{Enter}");
  expect(await screen.findByText("The account was created.")).toBeVisible();
  expect(sent[0]?.body).toMatchObject({ currency_code: "USD", opening_balance: "100.00", opening_rate: "3.65" });
});
