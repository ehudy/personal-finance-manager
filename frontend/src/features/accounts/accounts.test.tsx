import { act, screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { Account } from "../../api/client";
import { formatDay, today } from "../../lib/dates";
import { account, type Answers, bank, later, refusal, show } from "../../test-tools";

const button = (name: string | RegExp) => screen.findByRole("button", { name });
const dialog = () => screen.findByRole("dialog");

async function chooseInMenu(user: ReturnType<typeof show>["user"], name: string, action: string) {
  await user.click(await button(`Actions for ${name}`));
  await user.click(await screen.findByRole("menuitem", { name: action }));
}

test("a new account is sent exactly as typed, with the amount as text", async () => {
  const view = show("/accounts", { "POST /api/accounts": { id: 9 } });
  const { user, sent } = view;
  await user.click(await button("New account"));
  await user.type(within(await dialog()).getByLabelText("Name"), "Bank B");
  await user.selectOptions(screen.getByLabelText("Subtype"), "Checking");
  await user.selectOptions(screen.getByLabelText("Currency"), "USD - US dollar");
  await user.type(screen.getByLabelText("Opening date"), "5/1/26");
  await user.type(screen.getByLabelText("Opening balance"), "9,999,999,999,999.99");
  await user.type(screen.getByLabelText("Reference"), "12-345");
  await user.click(screen.getByLabelText(/favorites/));
  view.answers["GET /api/accounts"] = [{ ...account, name: "Bank B" }];
  await user.keyboard("{Enter}");

  expect(await screen.findByText("The account was created.")).toBeVisible();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getAllByRole("link", { name: /Bank B/ })).not.toHaveLength(0);
  expect(sent).toEqual([
    {
      to: "POST /api/accounts",
      body: {
        name: "Bank B", account_type_id: 1, account_subtype_id: 11, currency_code: "USD", opening_date: "2026-01-05",
        opening_balance: "9999999999999.99", opening_rate: null, institution: "", reference: "12-345", comments: "",
        is_favorite: true, is_archived: false, linked_account_id: null, cost_method: null,
      },
    },
  ]);
});

test("mistakes are explained at the inputs, and nothing is sent", async () => {
  const { user, sent } = show("/accounts");
  await user.click(await button("New account"));
  await user.type(screen.getByLabelText("Opening balance"), "1,23");
  await user.type(screen.getByLabelText("Opening date"), "31/02/2026");
  await user.click(await button("Create"));

  const name = screen.getByLabelText("Name");
  expect(name).toHaveAccessibleDescription("Enter a name.");
  expect(name).toHaveFocus();
  expect(screen.getByLabelText("Opening balance")).toHaveAccessibleDescription(/with a point before the decimals/);
  expect(screen.getByLabelText("Opening date")).toBeInvalid();
  // Correcting another input first does not move the cursor away from it.
  const date = screen.getByLabelText("Opening date");
  await user.clear(date);
  await user.type(date, "28/02/2026");
  expect(date).toHaveFocus();
  expect(date).toHaveValue("28/02/2026");
  expect(date).toBeValid();
  await user.type(name, "B");
  expect(name).toBeValid();
  expect(sent).toEqual([]);
});

test("the sign of another currency is explained and never ignored", async () => {
  const { user, sent } = show("/accounts", { "POST /api/accounts": { id: 9 } });
  await user.click(await button("New account"));
  await user.type(screen.getByLabelText("Name"), "Bank A");
  await user.type(screen.getByLabelText("Opening balance"), "$1,000{Enter}");
  expect(screen.getByLabelText("Opening balance")).toHaveAccessibleDescription(/because this amount is in ILS/);
  expect(sent).toEqual([]);
  await user.selectOptions(screen.getByLabelText("Currency"), "USD - US dollar");
  await user.click(await button("Create"));
  await screen.findByText("The account was created.");
  expect(sent[0]?.body).toMatchObject({ currency_code: "USD", opening_balance: "1000.00" });
});

test("trying another type does not lose the chosen subtype", async () => {
  const { user, sent } = show("/accounts", { "POST /api/accounts": { id: 9 } });
  await user.click(await button("New account"));
  await user.type(screen.getByLabelText("Name"), "Bank A");
  await user.selectOptions(screen.getByLabelText("Subtype"), "Checking");
  await user.selectOptions(screen.getByLabelText("Type"), "Credit cards");
  expect(screen.getByLabelText("Subtype")).toHaveDisplayValue("None");
  await user.click(await button("Create"));
  await screen.findByText("The account was created.");
  await user.click(await button("New account"));
  await user.type(screen.getByLabelText("Name"), "Bank B");
  await user.selectOptions(screen.getByLabelText("Subtype"), "Checking");
  await user.selectOptions(screen.getByLabelText("Type"), "Credit cards");
  await user.selectOptions(screen.getByLabelText("Type"), "Bank accounts");
  expect(screen.getByLabelText("Subtype")).toHaveDisplayValue("Checking");
  await user.click(await button("Create"));
  await waitFor(() => {
    expect(sent).toHaveLength(2);
  });
  expect(sent.map(({ body }) => body)).toMatchObject([
    { account_type_id: 2, account_subtype_id: null }, { account_type_id: 1, account_subtype_id: 11 },
  ]);
});

test("without any account type to choose, the form explains what to do", async () => {
  const { user, sent } = show("/accounts", { "GET /api/account-types": [{ ...bank, is_active: false }] });
  await user.click(await button("New account"));
  await user.type(screen.getByLabelText("Name"), "Bank A{Enter}");
  expect(screen.getByLabelText("Type")).toHaveAccessibleDescription(/All account types are hidden/);
  expect(sent).toEqual([]);
});

test("a refusal appears at its input, or below the form with its details", async () => {
  const taken = { code: "name_taken", title: "There is already one.", advice: "", details: [], field: "name" };
  const { user, answers } = show("/accounts", { "POST /api/accounts": () => refusal(409, taken) });
  await user.click(await button("New account"));
  await user.type(screen.getByLabelText("Name"), "Bank A");
  await user.click(await button("Create"));
  await waitFor(() => {
    expect(screen.getByLabelText("Name")).toHaveAccessibleDescription("There is already one.");
  });
  expect(screen.getByLabelText("Name")).toHaveFocus();
  expect(screen.queryByRole("alert")).toBeNull();

  const full = { code: "disk_full", title: "The disk is full.", advice: "Nothing was saved.", details: [], field: null };
  answers["POST /api/accounts"] = () => refusal(507, full);
  await user.click(await button("Create"));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("The disk is full.Nothing was saved.");
  expect(screen.getByLabelText("Name")).toHaveValue("Bank A");
  // Not in the part that scrolls, where a small window would hide it above a long form.
  expect(alert.closest(".overflow-y-auto")).toBeNull();
  expect(await button("Create")).toHaveFocus();
});

test("while a form is being saved, it cannot be left or sent again", async () => {
  const saving = later({ id: 9 });
  const { user, sent, router } = show("/accounts", { "POST /api/accounts": () => saving.promise });
  await user.click(await button("New account"));
  await user.type(screen.getByLabelText("Name"), "Bank A{Enter}{Enter}{Escape}");
  await user.click(await button("Create"));
  await user.click(await button("Cancel"));
  await waitFor(() => router.navigate("/payees"));
  expect(screen.getAllByRole("dialog")).toHaveLength(1); // and no question
  expect(await button("Create")).toHaveAttribute("aria-disabled", "true");

  saving.arrive();
  expect(await screen.findByText("The account was created.")).toBeVisible();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(router.state.location.pathname).toBe("/accounts");
  expect(sent).toHaveLength(1);
});

test("a form without changes cannot be left either while it is being saved", async () => {
  const saving = later(refusal(507, { code: "disk_full", title: "The disk is full.", advice: "", details: [], field: null }));
  const { user } = show("/accounts", { "GET /api/accounts": [account], "PUT /api/accounts/1": () => saving.promise });
  await chooseInMenu(user, "Bank A", "Edit ...");
  await user.click(await button("Save"));
  await user.keyboard("{Escape}");
  saving.arrive();
  expect(await screen.findByRole("alert")).toHaveTextContent("The disk is full.");
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("messages can also be read while a dialog is open", async () => {
  const archiving = later(null);
  const { user } = show("/accounts", { "GET /api/accounts": [account], "PUT /api/accounts/1": () => archiving.promise });
  await chooseInMenu(user, "Bank A", "Archive");
  await user.click(await button("New account"));
  archiving.arrive();
  await waitFor(() => {
    expect(screen.getByRole("status")).toHaveTextContent(/The account was archived/);
  });
  expect(screen.getByRole("dialog")).toBeVisible();
});

test("after a refusal, leaving asks what to do with the typed text", async () => {
  const saving = later(refusal(507, { code: "disk_full", title: "The disk is full.", advice: "", details: [], field: null }));
  const { user, router } = show("/accounts", { "POST /api/accounts": () => saving.promise });
  await user.click(await button("New account"));
  await user.type(screen.getByLabelText("Name"), "Bank A{Enter}");
  await waitFor(() => router.navigate("/payees"));
  saving.arrive();
  await user.click(await button("Keep editing"));
  expect(screen.getByRole("alert")).toHaveTextContent("The disk is full.");
  expect(screen.getByLabelText("Name")).toHaveValue("Bank A");
  expect(router.state.location.pathname).toBe("/accounts");
});

test("typed text is only discarded after a question in a dialog of the application", async () => {
  const { user } = show("/accounts");
  await user.click(await button("New account"));
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();

  await user.click(await button("New account"));
  await user.type(screen.getByLabelText("Name"), "Half a na");
  await user.keyboard("{Escape}");
  await user.click(await button("Keep editing"));
  expect(screen.getByLabelText("Name")).toHaveValue("Half a na");
  await user.keyboard("{Escape}");
  await user.click(await button("Discard"));
  expect(screen.queryByRole("dialog")).toBeNull();
  await waitFor(async () => {
    expect(await button("New account")).toHaveFocus();
  });
});

test("leaving the page asks too", async () => {
  const { user, router } = show("/accounts");
  await user.click(await button("New account"));
  await user.type(screen.getByLabelText("Name"), "Half a na");
  await waitFor(() => router.navigate("/payees"));
  await user.click(await button("Keep editing"));
  expect(router.state.location.pathname).toBe("/accounts");
  await waitFor(() => router.navigate("/payees"));
  await user.click(await button("Discard"));
  expect(await screen.findByRole("heading", { name: "Payees" })).toBeVisible();
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("a dialog without changes closes when the page is left, and does not come back", async () => {
  const { user, router } = show("/accounts");
  await user.click(await button("New account"));
  await waitFor(() => router.navigate("/payees"));
  expect(await screen.findByRole("heading", { name: "Payees" })).toBeVisible();
  expect(screen.queryByRole("dialog")).toBeNull();
  await waitFor(() => router.navigate(-1));
  expect(await screen.findByRole("heading", { name: "Accounts" })).toBeVisible();
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("an open form keeps the record that the user saw, whatever happens in another tab", async () => {
  const changed = { code: "changed_meanwhile", title: "Changed.", advice: "", details: [], field: null };
  const accounts: Answers = { "GET /api/accounts": [account], "PUT /api/accounts/1": () => refusal(409, changed) };
  const { user, sent, answers } = show("/accounts", accounts);
  await chooseInMenu(user, "Bank A", "Edit ...");
  await user.type(await screen.findByLabelText("Name"), "!");
  answers["GET /api/accounts"] = [{ ...account, name: "Other tab", version: 8 }];
  await user.click(await button("Save"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Changed.");
  await user.click(await button("Save"));
  await waitFor(() => {
    expect(sent).toHaveLength(2);
  });
  expect(sent.map(({ body }) => (body as { version: number }).version)).toEqual([7, 7]);

  answers["GET /api/accounts"] = []; // now it is even deleted there
  await user.click(await button("Save"));
  expect(await screen.findByText(/There are no accounts yet/)).toBeInTheDocument();
  expect(screen.getByLabelText("Name")).toHaveValue("Bank A!");
});

test("what depends on the entries of an account cannot be changed after the first one", async () => {
  const used: Account = { ...account, has_entries: true };
  const { user } = show("/accounts", {
    "GET /api/accounts": [used],
    "GET /api/account-types": [
      bank,
      { ...bank, id: 2, name: "Savings" },
      { ...bank, id: 3, name: "Pension", behavior: "valued" },
      { ...bank, id: 4, name: "Cards", ledger_class: "liability" },
      { ...bank, id: 5, name: "Hidden", is_active: false },
    ],
  });
  await chooseInMenu(user, "Bank A", "Edit ...");
  const types = within(await screen.findByLabelText("Type")).getAllByRole("option");
  expect(types.map((option) => option.textContent)).toEqual(["Bank accounts", "Savings"]);
  expect(screen.getByLabelText("Currency")).toBeDisabled();
});

test("a debt with a positive balance and a date in the future are pointed out", async () => {
  const { user } = show("/accounts");
  await user.click(await button("New account"));
  const balance = screen.getByLabelText("Opening balance");
  await user.selectOptions(screen.getByLabelText("Type"), "Credit cards");
  expect(balance).toHaveAccessibleDescription(/What you owe, with a minus sign/);
  await user.type(balance, "420");
  expect(balance).toHaveAccessibleDescription(/Type a minus sign before a debt/);
  const date = screen.getByLabelText("Opening date");
  expect(date).toHaveValue(formatDay(today()));
  await user.type(date, "+");
  expect(date).toHaveAccessibleDescription("This date is in the future.");
});

test("archiving sends the account unchanged except for that", async () => {
  const { user, sent } = show("/accounts/1", { "GET /api/accounts": [account], "PUT /api/accounts/1": null });
  await chooseInMenu(user, "Bank A", "Archive");
  expect(await screen.findByText(/The account was archived/)).toBeVisible();
  const {
    id, balance, projected_balance, projected_date, base_balance, base_rate, has_entries, securities_value, value, is_at_cost, has_old_price,
    valued_on, value_state, ...fields
  } = account;
  expect(sent).toEqual([{ to: "PUT /api/accounts/1", body: { ...fields, is_archived: true } }]);
});

const second = { ...account, id: 2, name: "Bank B" };

test("an archived account leaves the list, but not its message nor the place of the keyboard", async () => {
  const view = show("/accounts", { "GET /api/accounts": [account, second] });
  view.answers["PUT /api/accounts/1"] = () => {
    view.answers["GET /api/accounts"] = [{ ...account, is_archived: true }, second];
    return null;
  };
  await chooseInMenu(view.user, "Bank A", "Archive");
  expect(await screen.findByText(/The account was archived/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Actions for Bank A" })).toBeNull();
  expect(await button("Actions for Bank B")).toHaveFocus();
});

test("a refusal is shown even if its account has disappeared from the list", async () => {
  const gone = { code: "not_found", title: "This no longer exists.", advice: "", details: [], field: null };
  const view = show("/accounts", { "GET /api/accounts": [account] });
  view.answers["PUT /api/accounts/1"] = () => {
    view.answers["GET /api/accounts"] = [];
    return refusal(404, gone);
  };
  await chooseInMenu(view.user, "Bank A", "Archive");
  expect(await screen.findByRole("alert")).toHaveTextContent("This no longer exists.");
  expect(screen.getByRole("main")).toHaveFocus();
});

test("the page shows the total of all accounts, and what of it is hidden", async () => {
  const accounts = [
    { ...account, balance: "0.10", base_balance: "0.10" },
    { ...second, balance: "0.20", base_balance: "0.20" },
    { ...account, id: 3, name: "Old", balance: "12.34", base_balance: "12.34", is_archived: true },
    { ...account, id: 4, name: "Older", balance: "7.00", base_balance: "25.55", currency_code: "USD", is_archived: true },
  ];
  const { user, answers } = show("/accounts", { "GET /api/accounts": accounts, "PUT /api/settings": null });
  await screen.findByRole("heading", { name: "Accounts" });
  const totals = () => screen.getAllByRole("row").slice(-2).map((row) => row.textContent);
  expect(totals()).toEqual(["2 archived accounts, hidden₪37.89", "Total₪38.19"]);
  answers["GET /api/settings"] = { base_currency: "ILS", show_archived: true };
  await user.click(screen.getByLabelText("Show archived accounts"));
  await waitFor(() => {
    expect(totals()).toEqual([expect.stringMatching(/^Older/), "Total₪38.19"]);
  });
});

test("the accounts can be sorted and filtered by their type", async () => {
  const card = { ...account, id: 3, name: "Visa", account_type_id: 2, account_subtype_id: null, balance: "-5.00", base_balance: "-5.00" };
  const { user } = show("/accounts", { "GET /api/accounts": [card, second, account] });
  await screen.findByRole("heading", { name: "Accounts" });
  const table = within(screen.getByRole("main")).getByRole("table");
  const shown = () => [...table.querySelectorAll("tbody tr")].map((row) => [...row.children].slice(0, 2).map((cell) => cell.textContent));
  const [first, , last] = shown();
  expect(shown()).toHaveLength(3); // no rows for the types
  expect(first).toEqual(["Bank A", expect.any(String)]);
  expect(last?.[0]).toBe("Visa");
  const head = await button("Account type");
  await user.click(head);
  expect(head.closest("th")).toHaveAttribute("aria-sort", "ascending");
  await user.click(head);
  expect(shown()[0]?.[0]).toBe("Visa");
  await user.selectOptions(screen.getByLabelText("Filter by account type"), last?.[1] ?? "");
  expect(shown()).toEqual([last]);
  expect([...table.querySelectorAll("tfoot tr")].map((row) => row.textContent)).toEqual([
    `${last?.[1] ?? ""}, shown here-₪5.00`, expect.stringMatching(/^Total of all accounts/),
  ]);
  await user.selectOptions(screen.getByLabelText("Filter by account type"), "");
  expect(shown()).toHaveLength(3);
});

test("a double click never deletes twice, and the dialog waits for the answer", async () => {
  const deleting = later(null);
  const view = show("/accounts", { "GET /api/accounts": [account, second] });
  const { user, sent, answers, router } = view;
  answers["DELETE /api/accounts/1?version=7"] = () => deleting.promise;
  await chooseInMenu(user, "Bank A", "Delete ...");
  const confirm = await button("Delete");
  act(() => {
    confirm.click();
    confirm.click();
  });
  await user.keyboard("{Escape}");
  await waitFor(() => router.navigate("/payees"));
  expect(await dialog()).toHaveTextContent("Delete the account?");
  answers["GET /api/accounts"] = [second];
  deleting.arrive();
  expect(await screen.findByText("The account was deleted.")).toBeVisible();
  expect(sent).toHaveLength(1);
  await waitFor(async () => {
    expect(await button("Actions for Bank B")).toHaveFocus();
  });
});

test("a refused deletion lists what uses the account", async () => {
  const problem = {
    code: "in_use", title: "It is in use.", advice: "Archive it.", field: null, details: ["2 transactions"],
  };
  const { user } = show("/accounts/1", {
    "GET /api/accounts": [account],
    "DELETE /api/accounts/1?version=7": () => refusal(409, problem),
  });
  await chooseInMenu(user, "Bank A", "Delete ...");
  expect(await dialog()).toHaveTextContent("Its opening balance of ₪5,000.00 is deleted too.");
  expect(await button("Cancel")).toHaveFocus();
  await user.click(await button("Delete"));
  expect(await screen.findByRole("alert")).toHaveTextContent("It is in use.2 transactionsArchive it.");
  expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
});

test("after deleting the shown account, the list of accounts is shown", async () => {
  const view = show("/accounts/1", { "GET /api/accounts": [account] });
  view.answers["DELETE /api/accounts/1?version=7"] = () => {
    view.answers["GET /api/accounts"] = [];
    return null;
  };
  await chooseInMenu(view.user, "Bank A", "Delete ...");
  await view.user.click(await button("Delete"));
  expect(await screen.findByRole("heading", { name: "Accounts" })).toBeVisible();
  expect(screen.getByText("The account was deleted.")).toBeVisible();
});

test("an account that does not exist is explained", async () => {
  show("/accounts/99", { "GET /api/accounts": [account] });
  expect(await screen.findByRole("heading", { name: "This page does not exist" })).toBeVisible();
});
