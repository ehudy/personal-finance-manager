import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { Account, Row, View } from "../../api/client";
import { formatDay, today } from "../../lib/dates";
import { account, type Answers, category, later, list, payee, refusal, row, show } from "../../test-tools";

const other: Account = { ...account, id: 2, name: "Bank B", is_favorite: true };
const shop = row({ id: 12, transaction_id: 2, payee: "Corner Shop", payee_id: 1 });
const bakery = row({
  id: 14, transaction_id: 3, version: 4, payee: "Bakery", payee_id: 2, date: "2026-02-01", amount: "20.00", total: "20.00", entered_in: 2,
});

type Asked = View & Partial<Record<"around" | "offset" | "limit", string>>;

/** Opens a page with a list. `asked` has every request for its rows. */
async function open(address: string, at: string, given: Row[] = [shop, bakery], more: Answers = {}) {
  const asked: Asked[] = [];
  let rows = given;
  const page = show(address, {
    "GET /api/accounts": [account, other],
    "GET /api/categories": [category(1, "Food"), category(3, "Car")],
    "GET /api/payees": [payee(1, "Corner Shop"), payee(2, "Bakery")],
    [`GET ${at}`]: (query) => {
      const view = query as Asked;
      asked.push(view);
      const found = rows.filter(({ payee: name }) => (name ?? "").toLowerCase().includes((view.search ?? "").toLowerCase()));
      return { ...list(found)(query), sum: at.includes("register") ? "-30.00" : null };
    },
    ...more,
  });
  const grid = await screen.findByRole("grid");
  await waitFor(() => { expect(asked).toHaveLength(1); });
  return { ...page, grid, asked, setRows: (next: Row[]) => { rows = next; } };
}
const register = (rows?: Row[], more?: Answers) => open("/accounts/1", "/api/accounts/1/register", rows, more);
const everything = (rows?: Row[], more?: Answers) => open("/transactions", "/api/transactions", rows, more);
const bin = (rows?: Row[], more?: Answers) => open("/recycle-bin", "/api/recycle-bin", rows, more);

const heading = (name: string) => screen.getByRole("columnheader", { name });
const headings = () => screen.getAllByRole("columnheader").map(({ textContent }) => textContent).filter(Boolean);
const search = () => screen.getByRole("searchbox", { name: "Search (Ctrl+F)" });
const cells = (text: string) => screen.findByRole("gridcell", { name: text });

test("the search finds rows a moment after the last letter, and tells how many", async () => {
  const { user, asked } = await register();
  expect(asked).toEqual([{ limit: "300" }]); // the last ones, because there the latest entries are
  expect(screen.getByText("2 entries")).toBeVisible();
  await user.keyboard("{Control>}f{/Control}bak");
  expect(search()).toHaveFocus();
  expect(await screen.findByText("1 entry found, -₪30.00")).toBeVisible();
  expect(asked).toEqual([{ limit: "300" }, { search: "bak", limit: "300" }]); // and not once for every letter
  await user.keyboard("{Enter}");
  expect(await cells("01/02/2026")).toHaveFocus();
  await user.keyboard("{Control>}f{/Control}{Escape}");
  expect(await screen.findByText("2 entries")).toBeVisible();
  expect(search()).toHaveValue("");
  expect(await cells("01/02/2026")).toHaveFocus(); // the same entry, among all others
});

test("while other rows are loaded, everything around the old ones still belongs to them", async () => {
  let answer: () => void = () => undefined;
  const { user } = await register(undefined, {
    "GET /api/accounts/1/register?search=bak&limit=300": () =>
      new Promise((done) => {
        answer = () => {
          done({ ...(list([bakery])({}) as object), sum: "20.00" });
        };
      }),
  });
  await user.type(search(), "bak");
  await new Promise((done) => setTimeout(done, 400));
  expect(screen.getByText("2 entries")).toBeVisible(); // and not "found"
  answer();
  expect(await screen.findByText("1 entry found, ₪20.00")).toBeVisible();
});

test("an old balance never comes back, not even for a moment", async () => {
  const { user, answers } = await register([shop], { "GET /api/accounts/2/register": list([]), "GET /api/accounts/2/columns": null });
  expect(await cells("4,950.00")).toBeVisible();
  await user.click(screen.getAllByRole("link", { name: /Bank B/ })[0] ?? document.body);
  await screen.findByText("0 entries");
  const { promise, arrive } = later(list([{ ...shop, balance: "4000.00" }])({ limit: "300" }));
  answers["GET /api/accounts/1/register"] = () => promise;
  await user.click(screen.getByRole("link", { name: /Bank A/ }));
  await screen.findByRole("heading", { name: "Bank A" });
  await new Promise((done) => setTimeout(done, 100));
  expect(screen.queryByText("4,950.00")).toBeNull();
  arrive();
  expect(await cells("4,000.00")).toBeVisible();
});

test("the page on which the user already is can be chosen again", async () => {
  const { user } = await register();
  await user.keyboard("{Tab}{Tab}Shop");
  await user.click(screen.getByRole("link", { name: /Bank A/ }));
  expect(screen.queryByRole("dialog")).toBeNull();
  await waitFor(() => { expect(screen.getByLabelText("Payee")).toHaveFocus(); });
  expect(screen.getByLabelText("Payee")).toHaveValue("Shop");
});

test("nothing found is said clearly", async () => {
  const { user } = await register();
  await user.type(search(), "xyz");
  expect(await screen.findByText("Nothing was found.")).toBeVisible();
  expect(screen.getByRole("row", { name: "New entry" })).toBeVisible();
});

test("the filter asks for complete conditions only, and closing it ends it", async () => {
  const { user, asked } = await register();
  await user.click(screen.getByRole("button", { name: "Filter" }));
  expect(screen.getByLabelText("From date")).toHaveFocus();
  await user.keyboard("1/1/26{Tab}31/12/26{Tab}cor{Tab}foo{Tab}10{Tab}5x{Tab}");
  const bar = within(screen.getByRole("group", { name: "Filter" }));
  expect(bar.getByLabelText("Payee")).toHaveValue("Corner Shop");
  expect(bar.getByLabelText("Category or account")).toHaveValue("Food");
  expect(bar.getByLabelText("Largest amount")).toBeInvalid();
  expect(bar.getByRole("alert")).toBeVisible();
  await user.selectOptions(bar.getByLabelText("Direction"), "Only withdrawals");
  await waitFor(() => {
    expect(asked.at(-1)).toEqual({
      date_from: "2026-01-01", date_to: "2026-12-31", payee_id: "1", category_id: "1", amount_from: "10.00", direction: "outgoing",
      limit: "300",
    });
  });
  await user.click(screen.getByRole("button", { name: "Filter" }));
  await waitFor(() => { expect(asked.at(-1)).toEqual({ limit: "300" }); });
  expect(screen.queryByRole("group", { name: "Filter" })).toBeNull();
  await user.click(screen.getByRole("button", { name: "Filter" }));
  expect(screen.getByLabelText("Payee", { selector: "[data-field]" })).toHaveValue(""); // it begins empty again
});

test("a half-typed name is no mistake yet", async () => {
  const { user } = await register();
  await user.click(screen.getByRole("button", { name: "Filter" }));
  await user.keyboard("{Tab}{Tab}nobody");
  const field = screen.getByLabelText("Payee", { selector: "[data-field]" });
  expect(field).toBeValid();
  await user.tab();
  expect(field).toBeInvalid();
  expect(screen.getByText("There is no payee with this name.")).toBeVisible();
});

test("a heading sorts, also with the keyboard, and the third time ends it", async () => {
  const { user, asked } = await register();
  expect(heading("Date")).toHaveAttribute("aria-sort", "ascending");
  await user.click(heading("Payee"));
  await waitFor(() => { expect(asked.at(-1)).toEqual({ sort: "payee", offset: "0", limit: "300" }); });
  expect(heading("Payee")).toHaveAttribute("aria-sort", "ascending");
  await user.click(heading("Payee"));
  await waitFor(() => { expect(asked.at(-1)).toEqual({ sort: "payee", descending: "true", offset: "0", limit: "300" }); });
  expect(screen.getByLabelText("Date")).toHaveFocus(); // a click does not move the keyboard
  heading("Payee").focus();
  await user.keyboard("{Enter}");
  await waitFor(() => { expect(asked.at(-1)).toEqual({ limit: "300" }); });
  expect(heading("Payee")).not.toHaveAttribute("aria-sort");
  await user.click(heading("Balance")); // a running balance has no other order
  expect(asked.at(-1)).toEqual({ limit: "300" });
});

test("sorting, searching and filtering ask before a changed row disappears", async () => {
  const { user, asked } = await register();
  await user.keyboard("{ArrowUp}{F2}{Tab}8");
  await user.click(heading("Payee"));
  const question = within(screen.getByRole("dialog", { name: "Save this entry?" }));
  expect(asked).toHaveLength(1);
  await user.click(question.getByRole("button", { name: "Discard" }));
  await waitFor(() => { expect(asked.at(-1)).toMatchObject({ sort: "payee" }); });
});

test("a saved entry that is hidden by the search is mentioned, and can be shown", async () => {
  const { user, asked, setRows } = await register([shop], { "POST /api/transactions": () => {
    setRows([shop, { ...bakery, transaction_id: 20, id: 200, entered_in: 1 }]);
    return { id: 20 };
  } });
  await user.type(search(), "corner");
  await screen.findByText(/1 entry found/);
  await user.keyboard("{Alt>}n{/Alt}");
  expect(screen.getByLabelText("Date")).toHaveFocus();
  await user.keyboard("{Tab}{Tab}Bakery{Tab}Food{Tab}{Tab}{Tab}20{Enter}");
  expect(await screen.findByText(/The saved entry does not fit the search or the filter/)).toBeVisible();
  expect(asked.at(-1)).toEqual({ search: "corner", around: "20", limit: "300" });
  await user.click(screen.getByRole("button", { name: "Show everything" }));
  expect(await cells("Bakery")).toBeVisible();
  expect(asked.at(-1)).toEqual({ around: "20", limit: "300" });
  expect(search()).toHaveValue("");
  expect(screen.queryByText(/does not fit/)).toBeNull();
  expect(screen.getByLabelText("Date")).toHaveFocus();
});

test("a saved entry is not called hidden before that is known", async () => {
  const saved = { ...bakery, transaction_id: 20, id: 200, entered_in: 1 };
  const { promise, arrive } = later(list([shop, saved])({ limit: "300" }));
  let isAsked = false;
  const { user } = await register([shop], {
    "POST /api/transactions": { id: 20 },
    "GET /api/accounts/1/register?around=20&limit=300": () => {
      isAsked = true;
      return promise;
    },
  });
  await user.keyboard("{Tab}{Tab}Bakery{Tab}Food{Tab}{Tab}{Tab}20{Enter}");
  await waitFor(() => { expect(isAsked).toBe(true); });
  await new Promise((done) => setTimeout(done, 50));
  expect(screen.queryByText(/does not fit/)).toBeNull();
  arrive();
  expect(await cells("Bakery")).toBeVisible();
  expect(screen.queryByText(/does not fit/)).toBeNull();
});

test("an answer without the wanted rows is not asked for again and again", async () => {
  const complaints = vi.spyOn(console, "error");
  let times = 0;
  show("/accounts/1", {
    "GET /api/accounts": [account],
    "GET /api/accounts/1/register": () => {
      times += 1;
      return { count: 1000, sum: null, offset: 0, rows: [] };
    },
  });
  await screen.findByText("1,000 entries");
  await new Promise((done) => setTimeout(done, 200));
  expect(times).toBeLessThan(5);
  expect(complaints).not.toHaveBeenCalled(); // React says so if a page is drawn again and again
  complaints.mockRestore();
});

test("only a part of a long register is loaded, and more of it when it is needed", async () => {
  const many = Array.from({ length: 2000 }, (_, index) => row({ id: index + 1, transaction_id: index + 1, payee: `Shop ${index}` }));
  const { user, asked } = await register(many);
  expect(screen.getByRole("grid")).toHaveAttribute("aria-rowcount", "2002");
  expect(screen.getAllByRole("row").length).toBeLessThan(80);
  await user.keyboard("{Control>}{Home}{/Control}");
  expect(await cells("Shop 0")).toBeVisible();
  expect(asked.at(-1)).toEqual({ offset: "0", limit: "300" });
  expect(asked.length).toBeLessThan(5);
});

test("the columns are arranged with the keyboard, and remembered for this account", async () => {
  const { sent, user } = await register(undefined, { "PUT /api/accounts/1/columns": null, "DELETE /api/accounts/1/columns": null });
  heading("Payee").focus();
  await user.keyboard("{Control>}{ArrowLeft}{/Control}");
  expect(headings().slice(0, 3)).toEqual(["Date", "Payee", "Ref"]);
  expect(heading("Payee")).toHaveFocus();
  await user.keyboard("{Shift>}{ArrowRight}{/Shift}");
  await waitFor(() => { expect(sent).toHaveLength(1); }); // both changes together
  expect(sent[0]?.body).toMatchObject({
    order: ["date", "payee", "reference", "category", "transfer_account", "comment", "outgoing", "incoming", "currency",
      "exchange_rate", "clear_status", "balance"],
    hidden: ["transfer_account", "currency", "exchange_rate"],
  });
  const { widths } = sent[0]?.body as { widths: Record<string, number> };
  await user.keyboard("{Shift>}{ArrowLeft}{/Shift}");
  await waitFor(() => { expect(sent).toHaveLength(2); });
  expect((sent[1]?.body as { widths: Record<string, number> }).widths.payee).toBe((widths.payee ?? 0) - 10);

  await user.click(screen.getByRole("button", { name: "Columns" }));
  await user.click(screen.getByRole("menuitemcheckbox", { name: "Currency" }));
  await user.click(screen.getByRole("menuitemcheckbox", { name: "Ref" })); // the menu is still open
  expect(headings()).toContain("Currency");
  expect(headings()).not.toContain("Ref");
  await user.click(screen.getByRole("menuitem", { name: "Usual columns and widths" }));
  expect(headings().slice(0, 3)).toEqual(["Date", "Ref", "Payee"]);
  await waitFor(() => { expect(screen.getByRole("textbox", { name: "Date" })).toHaveFocus(); }); // back in the table
  await waitFor(() => { expect(sent.at(-1)).toEqual({ to: "DELETE /api/accounts/1/columns", body: null }); });
});

test("changed columns are not lost when the user goes on quickly", async () => {
  const { user, sent } = await register(undefined, {
    "PUT /api/accounts/1/columns": null, "PUT /api/accounts/2/columns": null, "GET /api/accounts/2/columns": null,
    "GET /api/accounts/2/register": list([]),
  });
  const arrange = async () => {
    heading("Payee").focus();
    await user.keyboard("{Control>}{ArrowLeft}{/Control}");
  };
  await arrange();
  await user.click(screen.getAllByRole("link", { name: /Bank B/ })[0] ?? document.body);
  await screen.findByRole("grid", { name: "Register of Bank B" });
  await arrange();
  fireEvent(window, new Event("pagehide")); // the tab is closed
  expect(sent.map(({ to }) => to)).toEqual(["PUT /api/accounts/1/columns", "PUT /api/accounts/2/columns"]);
  await new Promise((done) => setTimeout(done, 500));
  expect(sent).toHaveLength(2);
});

test("the last column cannot be hidden", async () => {
  const columns = { order: ["date", "payee"], hidden: [
    "reference", "payee", "category", "transfer_account", "comment", "outgoing", "incoming", "currency", "exchange_rate", "clear_status",
    "balance",
  ], widths: {} };
  const { user } = await register(undefined, { "GET /api/accounts/1/columns": columns });
  expect(headings()).toEqual(["Date"]);
  await user.click(screen.getByRole("button", { name: "Columns" }));
  await user.click(screen.getByRole("menuitemcheckbox", { name: "Date" }));
  expect(headings()).toEqual(["Date"]);
});

test("a cell is copied with its complete text, and a field as in every program", async () => {
  const { user } = await register();
  const copied: string[] = [];
  const copy = () => {
    const clipboardData = { setData: (_: string, text: string) => copied.push(text) };
    return fireEvent.copy(document.activeElement ?? document.body, { clipboardData });
  };
  expect(copy()).toBe(true); // the browser copies what is marked in the field
  await user.keyboard("{ArrowUp}{ArrowRight}{ArrowRight}");
  expect(await cells("Bakery")).toHaveFocus();
  expect(copy()).toBe(false);
  expect(copied).toEqual(["Bakery"]);
});

test("all entries are listed with their accounts, the latest first", async () => {
  const { asked } = await everything([bakery, shop]);
  expect(asked).toEqual([{ offset: "0", limit: "300" }]);
  expect(heading("Date")).toHaveAttribute("aria-sort", "descending");
  expect(headings()).toEqual(["Date", "Account", "Ref", "Payee", "Category", "Comment", "Withdrawal", "Deposit", "Currency", "Exchange rate"]);
  const [first] = screen.getAllByRole("row").slice(1);
  expect(first).toHaveTextContent("01/02/2026Bank BBakeryFood20.00ILS");
  expect(first).toHaveAttribute("aria-selected", "true");
  expect(await cells("01/02/2026")).toHaveFocus();
});

test("an entry is changed in the window, from the list of all entries", async () => {
  const { user, sent, asked } = await everything([bakery, shop], { "PUT /api/transactions/3": null });
  await user.keyboard("{Enter}");
  const dialog = within(screen.getByRole("dialog", { name: "Edit entry" }));
  expect(dialog.getByLabelText("Account")).toHaveDisplayValue("Bank B (ILS)");
  await user.type(dialog.getByLabelText("Comment"), "New{Enter}");
  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  expect(sent.at(-1)).toMatchObject({ to: "PUT /api/transactions/3", body: { account_id: 2, comment: "New", version: 4 } });
  expect(asked).toHaveLength(2);
  expect(await cells("01/02/2026")).toHaveFocus();
});

test("a new entry begins in a favorite account", async () => {
  const { user, sent } = await everything([], { "POST /api/transactions": { id: 20 } });
  expect(screen.getByText("There are no entries.")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "New entry" }));
  const dialog = within(screen.getByRole("dialog", { name: "New entry" }));
  expect(dialog.getByLabelText("Account")).toHaveDisplayValue("Bank B (ILS)");
  await user.type(dialog.getByLabelText("Deposit"), "5");
  await user.type(dialog.getByLabelText("Category or account, line 1"), "food{Tab}{Enter}");
  await waitFor(() => { expect(sent.at(-1)).toMatchObject({ to: "POST /api/transactions", body: { account_id: 2, amount: "5.00" } }); });
});

test("a new entry is typed in the last row of all entries, with its account", async () => {
  const { user, sent } = await everything(undefined, { "POST /api/transactions": { id: 20 } });
  const field = (name: string) => within(screen.getByRole("row", { name: "New entry" })).getByLabelText(name);
  await user.keyboard("{Alt>}n{/Alt}");
  expect(field("Date")).toHaveFocus();
  expect(field("Account")).toHaveValue("Bank B");
  expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  await user.keyboard("{Tab}bank a{Tab}{Tab}Kiosk{Tab}food{Tab}Sweets{Tab}7");
  expect(field("Account")).toHaveValue("Bank A");
  await user.keyboard("{Tab}{Tab}{Enter}"); // the checkmark follows the last field
  await waitFor(() => { expect(sent.filter(({ to }) => to.startsWith("POST"))).toHaveLength(1); });
  expect(sent.find(({ to }) => to.startsWith("POST"))?.body).toMatchObject({
    account_id: 1, amount: "-7.00", payee_name: "Kiosk", comment: "Sweets", lines: [{ category_id: 1, amount: "-7.00" }],
  });
  expect(field("Date")).toHaveFocus();
  expect(field("Payee")).toHaveValue("");
  expect(field("Account")).toHaveValue("Bank A"); // the next one probably belongs there too
});

test("the account of a new entry is always one that exists", async () => {
  const { user } = await everything(undefined, { "GET /api/accounts": [account, other, { ...other, id: 3, name: "Closed", is_archived: true }] });
  const field = screen.getByLabelText("Account");
  await user.keyboard("{Alt>}n{/Alt}{Tab}clo");
  expect(field).toHaveValue("Bank B"); // no letter was accepted
  await user.clear(field);
  expect(field).toHaveValue("");
  expect(field).toHaveAttribute("placeholder", "Bank B"); // still the one that applies
  await user.keyboard("a{Escape}{Tab}");
  expect(field).toHaveValue("Bank A");
});

test("the typed row of all entries is not lost", async () => {
  const { user, router } = await everything(undefined, { "GET /api/payees": [payee(1, "Corner Shop")] });
  await user.click(screen.getByLabelText("Comment"));
  await user.keyboard("Half typed");
  await user.click(screen.getByRole("link", { name: "Payees" }));
  const question = within(screen.getByRole("dialog", { name: "Save this entry?" }));
  await user.click(question.getByRole("button", { name: "Keep editing" }));
  expect(screen.getByLabelText("Comment")).toHaveValue("Half typed");
  await user.click(screen.getByRole("button", { name: "Split / details ..." }));
  expect(within(screen.getByRole("dialog", { name: "New entry" })).getByLabelText("Comment")).toHaveValue("Half typed");
  await user.keyboard("{Escape}");
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  await user.click(screen.getByRole("button", { name: "Discard" }));
  expect(screen.getByLabelText("Comment")).toHaveValue("");
  await user.click(screen.getByRole("link", { name: "Payees" }));
  expect(router.state.location.pathname).toBe("/payees");
});

test("a mistake in the row of all entries is shown at its field", async () => {
  const { user, sent } = await everything();
  await user.click(screen.getByLabelText("Withdrawal"));
  await user.keyboard("7{Tab}{Tab}{Enter}");
  expect(sent.filter(({ to }) => to.startsWith("POST"))).toHaveLength(0);
  expect(screen.getByLabelText("Category")).toHaveFocus();
  expect(screen.getByLabelText("Category")).toBeInvalid();
  await user.keyboard("{Escape}{Escape}"); // the list of categories, and then the entry
  await user.click(screen.getByRole("button", { name: "Discard" })); // or else its draft is kept during the next test
  expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
});

test("the menu of all entries leads to the register", async () => {
  const { user, router } = await everything(undefined, { "GET /api/accounts/2/register": list([]), "GET /api/accounts/2/columns": null });
  fireEvent.contextMenu(await cells("Bakery"));
  expect(screen.getAllByRole("menuitem").map(({ textContent }) => textContent)).toEqual([
    "EditEnter", "Duplicate", "Make recurring ...", 'Show in "\u2068Bank B\u2069"', "Delete ...Ctrl+D",
  ]);
  await user.click(screen.getByRole("menuitem", { name: /Show in/ }));
  expect(router.state.location.pathname).toBe("/accounts/2");
});

test("a deleted entry is restored", async () => {
  const deleted = { ...shop, deleted_at: "2026-03-01T10:20:00Z", version: 3, balance: null };
  const { user, sent, setRows, asked } = await bin([deleted], { "POST /api/recycle-bin/2/restore": () => {
    setRows([]);
    return null;
  } });
  expect(asked).toEqual([{ offset: "0", limit: "300" }]);
  expect(headings()[0]).toBe("Deleted");
  expect(heading("Deleted")).toHaveAttribute("aria-sort", "descending");
  await user.keyboard("{Enter}");
  expect(screen.getAllByRole("menuitem").map(({ textContent }) => textContent)).toEqual(["Restore", "Delete for good ..."]);
  await user.keyboard("{Enter}");
  expect(await screen.findByText("The entry was restored.")).toBeVisible();
  expect(sent).toEqual([{ to: "POST /api/recycle-bin/2/restore", body: { version: 3, confirmed: null } }]);
  expect(screen.getByText("The recycle bin is empty.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Empty the recycle bin ..." })).toBeDisabled();
});

test("the keyboard goes on with the next row when its own row disappears", async () => {
  const { user, setRows } = await bin([shop, bakery], { "POST /api/recycle-bin/3/restore": () => {
    setRows([shop]);
    return null;
  } });
  await user.keyboard("{ArrowDown}{Enter}{Enter}");
  await waitFor(() => { expect(screen.queryByText("Bakery")).toBeNull(); });
  expect(document.activeElement).toHaveAttribute("data-cell", "0:deleted_at");
});

test("a refused restoration is explained", async () => {
  const problem = { code: "x", title: 'The account "Bank A" is archived.', advice: "Restore the account first." };
  const { user } = await bin([shop], { "POST /api/recycle-bin/2/restore": () => refusal(409, problem) });
  await user.keyboard("{Enter}{Enter}");
  expect(await screen.findByText(/Restore the account first/)).toBeVisible();
  expect(await cells("Corner Shop")).toBeVisible();
});

test("deleting for good needs a confirmation, for one entry and for all", async () => {
  const { user, sent } = await bin([shop, bakery], { "DELETE /api/recycle-bin/2": null, "DELETE /api/recycle-bin": null });
  fireEvent.contextMenu(await cells("Corner Shop"));
  await user.click(screen.getByRole("menuitem", { name: "Delete for good ..." }));
  expect(screen.getByRole("dialog", { name: "Delete the entry?" })).toHaveTextContent(
    "05/01/2026, Corner Shop, 50.00 will be deleted. This cannot be undone.",
  );
  expect(sent).toEqual([]);
  await user.click(screen.getByRole("button", { name: "Delete" }));
  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  await user.click(screen.getByRole("button", { name: "Empty the recycle bin ..." }));
  expect(screen.getByRole("dialog", { name: "Empty the recycle bin?" })).toHaveTextContent("All 2 entries in the recycle bin will be deleted.");
  await user.click(screen.getByRole("button", { name: "Delete" }));
  expect(await screen.findByText("The recycle bin is empty.")).toBeVisible();
  expect(sent.map(({ to }) => to)).toEqual(["DELETE /api/recycle-bin/2?version=1", "DELETE /api/recycle-bin?seen=a1b2"]);
});

test("a filtered recycle bin is not emptied, because more would disappear than the user sees", async () => {
  const { user } = await bin();
  await user.type(search(), "corner");
  await screen.findByText("1 entry found");
  expect(screen.getByRole("button", { name: "Empty the recycle bin ..." })).toBeDisabled();
});

test("after a search without results, the keyboard stays with the new entry", async () => {
  const { user } = await register();
  await user.type(search(), "zzz");
  await screen.findByText("Nothing was found.");
  await user.keyboard("{Enter}");
  await user.clear(search());
  await cells("Corner Shop");
  expect(screen.queryAllByRole("row", { selected: true })).toEqual([]); // none of the older entries
  await user.keyboard("{Escape}");
  await waitFor(() => { expect(screen.getByLabelText("Date")).toHaveFocus(); });
});

test("an emptied condition stays empty", async () => {
  const { user } = await register();
  await user.click(screen.getByRole("button", { name: "Filter" }));
  for (const name of ["Payee", "Category or account"]) {
    const field = screen.getByLabelText(name, { selector: "[data-field]" });
    await user.type(field, "Co{Backspace}{Backspace}{Tab}");
    expect(field).toHaveValue("");
  }
});

test("a letter in the list of all entries goes into the field of its column", async () => {
  const { user } = await everything([shop]);
  await waitFor(() => { expect(screen.getByRole("gridcell", { name: "Corner Shop" })).toBeVisible(); });
  await user.click(screen.getByRole("gridcell", { name: "Corner Shop" }));
  await user.keyboard("K");
  const window = within(screen.getByRole("dialog", { name: "Edit entry" }));
  expect(window.getByLabelText("Payee")).toHaveValue("K");
  expect(window.getByLabelText("Payee")).toHaveFocus();
  expect(window.getByLabelText("Account")).toHaveDisplayValue("Bank A (ILS)");
});

test("in the list of all entries, a letter without a field does nothing", async () => {
  const opening = row({ id: 1, transaction_id: 1, kind: "opening_balance", comment: "Opening", lines: [] });
  const split = row({
    id: 16, transaction_id: 5, payee: "Market", lines: [
      { category_id: 1, account_id: null, is_adjustment: false, amount: "-10.00", other_amount: null, comment: null },
      { category_id: 3, account_id: null, is_adjustment: false, amount: "-40.00", other_amount: null, comment: null },
    ],
  });
  const { user } = await everything([opening, split, shop]);
  await user.click(await cells("Split"));
  await user.keyboard("F");
  expect(screen.queryByRole("dialog")).toBeNull();
  await user.keyboard("{Home}{ArrowUp}5");
  expect(screen.queryByRole("dialog")).toBeNull();
  await user.keyboard("{Enter}");
  expect(within(screen.getByRole("dialog", { name: "Edit account" })).getByLabelText("Opening balance")).toHaveFocus();
  await user.keyboard("{Escape}");
  await user.click(await cells("Corner Shop"));
  await user.keyboard("{Home}+");
  const window = within(screen.getByRole("dialog", { name: "Edit entry" }));
  expect(window.getByLabelText("Date")).toHaveValue("06/01/2026");
  expect(window.getByLabelText("Date")).toHaveFocus();
});

test("a copy in the list of all entries belongs to the same account, and has the date of today", async () => {
  const transfer = row({
    id: 30, transaction_id: 4, entered_in: 2, comment: "Rent",
    lines: [{ category_id: null, account_id: 1, is_adjustment: false, amount: "-50.00", other_amount: null, comment: null }],
  });
  const { user, sent } = await everything([transfer], { "POST /api/transactions": { id: 9 } });
  fireEvent.contextMenu(await cells("Rent"));
  await user.click(screen.getByRole("menuitem", { name: "Duplicate" }));
  const window = within(screen.getByRole("dialog", { name: "New entry" }));
  expect(window.getByLabelText("Date")).toHaveValue(formatDay(today()));
  expect(window.getByLabelText("Category or account, line 1")).toHaveValue("[Bank A]");
  await user.click(window.getByRole("button", { name: "Save" }));
  await waitFor(() => { expect(sent.filter(({ to }) => to.startsWith("POST"))).toHaveLength(1); });
  expect(sent.find(({ to }) => to.startsWith("POST"))?.body).toMatchObject({
    account_id: 2, date: today(), lines: [{ category_id: null, account_id: 1, is_adjustment: false, amount: "-50.00", other_amount: null, comment: "" }],
  });
});
