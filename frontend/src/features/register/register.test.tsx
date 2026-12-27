import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import type { Account, EntryFields, Row } from "../../api/client";
import { add } from "../../lib/money";
import { account, type Answers, category, later, list, payee, refusal, row, show } from "../../test-tools";

const TODAY = "24/01/2026";
const other: Account = { ...account, id: 2, name: "Bank B" };
const card: Account = { ...account, id: 3, name: "Visa", account_type_id: 2 };

afterEach(() => {
  vi.useRealTimers();
});

/** Two payments of the fifth of January, as the server has them. */
const shop = row({ id: 12, transaction_id: 2, payee: "Corner Shop", payee_id: 1, reference: "7", comment: "Bread" });
const bakery = row({ id: 14, transaction_id: 3, payee: "Bakery", payee_id: 2, amount: "-20.00", total: "-20.00",
  lines: [{ category_id: 2, account_id: null, is_adjustment: false, amount: "-20.00", other_amount: null, comment: null }] });

/** Opens the register of the first account. It remembers what is saved, and has the right balances afterwards. */
async function open(given: Row[] = [shop, bakery], more: Answers = {}, address = "/accounts/1") {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(2026, 0, 24, 12) });
  let rows = given;
  const read = () => {
    let balance = "5000.00";
    return rows.map((one) => ({ ...one, balance: (balance = add([balance, one.amount])) }));
  };
  const rowOf = (id: number, version: number, fields: EntryFields): Row => row({
    id: id * 10, transaction_id: id, version, date: fields.date, reference: fields.reference || null,
    payee: fields.payee_name ?? (fields.payee_id === null ? null : "Corner Shop"), payee_id: fields.payee_id ?? 9,
    comment: fields.comment || null, amount: fields.amount, total: fields.amount,
    lines: fields.lines.map((line) => ({ ...line, comment: line.comment || null })),
  });
  const page = show(address, {
    "GET /api/accounts": [account, other, card],
    "GET /api/categories": [
      category(1, "Food"), category(2, "Bakery goods", { parent_id: 1 }), category(3, "Car"), category(4, "Salary", { kind: "income" }),
    ],
    "GET /api/payees": [payee(1, "Corner Shop", { last_used: "2026-01-05" }), payee(2, "Bakery"), payee(3, "Employer")],
    "GET /api/accounts/1/register": (query) => list(read())(query),
    "GET /api/accounts/1/remembered": (query) => {
      const { payee_id } = query as { payee_id: string };
      const last = rows.findLast((one) => String(one.payee_id) === payee_id);
      return { amount: last?.total ?? null, lines: last?.lines ?? [], category_ids: [] };
    },
    "POST /api/transactions": (fields) => {
      const id = 20 + rows.length;
      rows = [...rows, rowOf(id, 1, fields as EntryFields)];
      return { id };
    },
    "PUT /api/transactions/2": (fields) => {
      rows = rows.map((one) => (one.transaction_id === 2 ? rowOf(2, 2, fields as EntryFields) : one));
      return null;
    },
    "DELETE /api/transactions/2": () => {
      rows = rows.filter(({ transaction_id }) => transaction_id !== 2);
      return null;
    },
    ...more,
  });
  const drafts = () => page.sent.filter(({ to }) => to.includes("/api/drafts/")).map(({ to }) => to.split(" ")[0]);
  const saved = () => page.sent.filter(({ to }) => !to.includes("/api/drafts/"));
  const grid = await screen.findByRole("grid");
  await waitFor(() => { expect(screen.queryByText("Opening ...")).toBeNull(); });
  return { ...page, grid, drafts, saved };
}

const newRow = () => within(screen.getByRole("row", { name: "New entry" }));
/** The texts of all rows, without the headings and the row for a new entry. */
const texts = () =>
  screen.getAllByRole("row").slice(1, -1).map((one) =>
    within(one).getAllByRole("gridcell").map((cell) => cell.querySelector("input")?.value ?? cell.textContent).slice(0, 9).join("|"),
  );
const cell = (text: string) => screen.getByRole("gridcell", { name: text });
const problem = () => screen.getAllByRole("alert").map(({ textContent }) => textContent).join("");

test("shows the entries with their balances, and begins in the row for a new entry", async () => {
  await open();
  expect(texts()).toEqual([
    "05/01/2026|7|Corner Shop|Food|Bread|50.00|||4,950.00",
    "05/01/2026||Bakery|Food: Bakery goods||20.00|||4,930.00",
  ]);
  expect(screen.getAllByRole("columnheader").map(({ textContent }) => textContent)).toEqual([
    "Date", "Ref", "Payee", "Category", "Comment", "Withdrawal", "Deposit", "Clr", "Balance", "",
  ]);
  expect(newRow().getByLabelText("Date")).toHaveFocus();
  expect(newRow().getByLabelText("Date")).toHaveValue(TODAY);
  expect(screen.getByText("2 entries")).toBeVisible();
});

test("today's balance is told apart from the projected one", async () => {
  const later = { ...account, balance: "4930.00", projected_balance: "4830.00", projected_date: "2026-02-03" };
  await open([shop, bakery, row({ id: 40, transaction_id: 9, payee: "Landlord", date: "2026-02-03", amount: "-100.00" })], {
    "GET /api/accounts": [later, other, card],
  });
  expect(screen.getByText("Balance today").parentElement).toHaveTextContent("₪4,930.00");
  expect(screen.getByText("Projected, 03/02/2026").parentElement).toHaveTextContent("₪4,830.00");
  expect(within(cell("4,830.00")).getByTitle(/^Projected/)).toBeVisible();
  expect(within(cell("4,930.00")).queryByTitle(/^Projected/)).toBeNull();
  const [, today, upcoming] = screen.getAllByRole("row").slice(1);
  expect(today).not.toHaveClass("bg-upcoming");
  expect(upcoming).toHaveClass("bg-upcoming");
});

test("a checkmark and an X appear at the end of the row as soon as something is typed", async () => {
  const { user, saved } = await open();
  const buttons = () => screen.queryAllByRole("button", { name: /^(Save|Cancel)$/ });
  expect(buttons()).toHaveLength(0);
  await user.click(newRow().getByLabelText("Payee"));
  await user.keyboard("Kiosk{Tab}car{Tab}{Tab}5");
  expect(newRow().getAllByRole("button", { name: /^(Save|Cancel)$/ })).toHaveLength(2);
  await user.click(newRow().getByRole("button", { name: "Save" }));
  await waitFor(() => { expect(saved()).toHaveLength(1); });
  expect(newRow().getByLabelText("Payee")).toHaveValue("");
  expect(newRow().getByLabelText("Date")).toHaveFocus();
  expect(buttons()).toHaveLength(0);

  await user.click(cell("Bread"));
  await user.keyboard("{Enter}"); // while an older entry is changed, the two belong to its row
  expect(newRow().queryAllByRole("button")).toHaveLength(0);
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(buttons()).toHaveLength(0);
});

test("an entry is typed with the keyboard, and the next one can begin at once", async () => {
  const post = later({ id: 20 });
  const { user, saved } = await open([shop], { "POST /api/transactions": () => post.promise });
  await user.keyboard("-"); // yesterday
  await user.tab();
  await user.keyboard("1041");
  await user.tab();
  await user.keyboard("New Shop");
  await user.tab();
  await user.keyboard("car");
  await user.tab();
  await user.keyboard("Tyres");
  await user.tab();
  await user.keyboard("1,200.5{Enter}");
  await waitFor(() => { expect(saved()).toHaveLength(1); });
  expect(saved()[0]).toEqual({
    to: "POST /api/transactions",
    body: {
      account_id: 1, date: "2026-01-23", reference: "1041", payee_id: null, payee_name: "New Shop", comment: "Tyres",
      amount: "-1200.50", original_currency: null, original_amount: null, rate: null,
      lines: [{ category_id: 3, account_id: null, is_adjustment: false, amount: "-1200.50", other_amount: null, comment: "" }],
      request_id: expect.stringMatching(/^[0-9a-f-]{36}$/) as string,
    },
  });
  // It is not saved yet, but the next one is ready, with the same date.
  expect(newRow().getByLabelText("Date")).toHaveFocus();
  expect(newRow().getByLabelText("Date")).toHaveValue("23/01/2026");
  expect(newRow().getByLabelText("Payee")).toHaveValue("");
  await user.tab();
  await user.keyboard("1042");
  post.arrive();
  await waitFor(() => { expect(screen.getByRole("button", { name: "Save" })).toBeEnabled(); });
  expect(newRow().getByLabelText("Ref")).toHaveValue("1042");
  expect(newRow().getByLabelText("Ref")).toHaveFocus();
});

test("a saved entry appears with the new balance", async () => {
  const { user } = await open();
  await user.keyboard("{Tab}{Tab}Employer{Tab}Salary{Tab}{Tab}{Tab}9000{Enter}");
  expect(await screen.findByText("13,930.00")).toBeVisible();
  expect(texts().at(-1)).toBe("24/01/2026||Employer|Salary|||9,000.00||13,930.00");
});

test("a known payee brings the category and the amount of its last entry", async () => {
  const { user } = await open();
  await user.keyboard("{Tab}{Tab}cor");
  expect(screen.getByRole("option", { name: "Corner Shop" })).toBeVisible();
  await user.tab();
  await waitFor(() => { expect(newRow().getByLabelText("Withdrawal")).toHaveValue("50.00"); });
  expect(newRow().getByLabelText("Payee")).toHaveValue("Corner Shop");
  expect(newRow().getByLabelText("Category")).toHaveValue("Food");
  // It was the wrong one. What was filled in for it goes with it.
  await user.tab({ shift: true });
  await user.keyboard("bak{Tab}");
  await waitFor(() => { expect(newRow().getByLabelText("Withdrawal")).toHaveValue("20.00"); });
  expect(newRow().getByLabelText("Category")).toHaveValue("Food: Bakery goods");
});

test("an amount that was typed stays when a payee is chosen, and also when another one follows", async () => {
  const { user } = await open();
  await user.click(newRow().getByLabelText("Withdrawal"));
  await user.keyboard("12.5");
  for (const [name, category] of [["cor", "Food"], ["bak", "Food: Bakery goods"]] as const) {
    await user.click(newRow().getByLabelText("Payee"));
    await user.clear(newRow().getByLabelText("Payee"));
    await user.keyboard(`${name}{Tab}`);
    await waitFor(() => { expect(newRow().getByLabelText("Category")).toHaveValue(category); });
    expect(newRow().getByLabelText("Withdrawal")).toHaveValue("12.50");
  }
});

test("the first digit replaces a suggested amount, also after a click", async () => {
  const { user } = await open();
  await user.keyboard("{Tab}{Tab}cor{Tab}");
  const amount = () => newRow().getByLabelText<HTMLInputElement>("Withdrawal");
  await waitFor(() => { expect(amount()).toHaveValue("50.00"); });
  await user.click(amount());
  await user.click(newRow().getByLabelText("Comment"));
  expect(amount()).toHaveValue("50.00"); // only looked at
  await user.click(amount());
  await user.keyboard("7.2");
  await user.click(newRow().getByLabelText("Comment"));
  expect(amount()).toHaveValue("7.20");
});

test("a mistake is explained, and the keyboard goes there", async () => {
  const { user, saved } = await open();
  await user.keyboard("{Tab}{Tab}Shop{Tab}Fod{Escape}{Tab}{Tab}5{Enter}");
  expect(newRow().getByLabelText("Category")).toHaveFocus();
  expect(newRow().getByLabelText("Category")).toBeInvalid();
  expect(newRow().getByLabelText("Category")).toHaveAccessibleDescription(/There is no category or account with the name "\u2068Fod/);
  expect(saved()).toEqual([]);
  await user.keyboard("Food{Enter}");
  expect(problem()).toBe("");
  await user.keyboard("{Enter}");
  await waitFor(() => { expect(saved()).toHaveLength(1); });
});

test("an amount that cannot be read is explained in its field", async () => {
  const { user } = await open();
  await user.keyboard("{Tab}{Tab}{Tab}Food{Tab}{Tab}1,23{Enter}");
  expect(newRow().getByLabelText("Withdrawal")).toHaveFocus();
  expect(newRow().getByLabelText("Withdrawal")).toHaveAccessibleDescription(/point before the decimals/);
  expect(newRow().getByLabelText("Deposit")).toBeValid();
});

test("a category can be created while typing", async () => {
  const { user, answers, sent } = await open();
  answers["POST /api/categories"] = () => {
    answers["GET /api/categories"] = [category(1, "Food"), category(8, "Snacks", { parent_id: 1 })];
    return { id: 8 };
  };
  await user.keyboard("{Tab}{Tab}{Tab}food: snacks");
  expect(screen.getByRole("option")).toHaveTextContent('New category "\u2068food: snacks\u2069" ...');
  await user.keyboard("{Enter}");
  const dialog = within(await screen.findByRole("dialog", { name: "New category" }));
  expect(dialog.getByLabelText("Name")).toHaveValue("snacks");
  expect(dialog.getByLabelText("Belongs to")).toHaveDisplayValue("Food");
  await user.keyboard("{Enter}");
  await waitFor(() => { expect(newRow().getByLabelText("Category")).toHaveValue("Food: Snacks"); });
  expect(sent).toContainEqual({ to: "POST /api/categories", body: { name: "snacks", kind: "expense", parent_id: 1, is_active: true } });
  expect(newRow().getByLabelText("Category")).toHaveFocus();
});

test("what could not be saved is listed, and can be continued", async () => {
  const refused = { code: "x", title: "The date is before the opening date.", advice: "Correct it.", field: "date" };
  const { user, answers, saved, sent } = await open([shop], { "POST /api/transactions": () => refusal(422, refused) });
  await user.keyboard("{Tab}{Tab}New Shop{Tab}Food{Tab}{Tab}5{Enter}");
  const listed = await screen.findByText(/Not saved:/);
  expect(listed.parentElement).toHaveTextContent("Not saved: 24/01/2026, New Shop, 5. The date is before the opening date. Correct it.");
  expect(screen.getByRole("img", { name: "An entry was not saved" })).toBeVisible(); // in the sidebar
  const { request_id } = saved()[0]?.body as { request_id: string };
  expect(sent.at(-1)?.to).toBe(`PUT /api/drafts/${request_id}`); // also if the browser is closed now
  // The user had already begun with the next one, so that one is asked for first.
  await user.keyboard("{Tab}next");
  await user.click(screen.getByRole("button", { name: "Continue" }));
  await user.click(within(screen.getByRole("dialog", { name: "Save this entry?" })).getByRole("button", { name: "Discard" }));
  expect(newRow().getByLabelText("Payee")).toHaveValue("New Shop");
  expect(newRow().getByLabelText("Date")).toBeInvalid();
  expect(screen.queryByText(/Not saved:/)).toBeNull();
  expect(screen.queryByRole("img", { name: "An entry was not saved" })).toBeNull();
  // The second attempt has the same number, so it can never be saved twice.
  answers["POST /api/transactions"] = { id: 20 };
  await user.keyboard("{Enter}");
  await waitFor(() => { expect(saved()).toHaveLength(2); });
  expect(saved()[1]?.body).toMatchObject({ request_id });
});

test("entries are saved in the order in which they were typed", async () => {
  const { promise, arrive } = later({ id: 20 });
  const { user, saved } = await open([shop], { "POST /api/transactions": () => promise });
  await user.keyboard("{Tab}{Tab}First{Tab}Food{Tab}{Tab}1{Enter}{Tab}{Tab}Second{Tab}Food{Tab}{Tab}2{Enter}");
  await new Promise((done) => setTimeout(done, 100));
  expect(saved()).toHaveLength(1);
  arrive();
  await waitFor(() => { expect(saved()).toHaveLength(2); });
  expect(saved().map(({ body }) => (body as EntryFields).payee_name)).toEqual(["First", "Second"]);
});

test("a failure is told on whatever page the user is by then", async () => {
  const { promise, arrive } = later(refusal(507, { code: "x", title: "The disk is full.", advice: "Nothing was saved." }));
  const { user } = await open([shop], { "POST /api/transactions": () => promise });
  await user.keyboard("{Tab}{Tab}New Shop{Tab}Food{Tab}{Tab}5{Enter}");
  await user.click(screen.getByRole("link", { name: "Payees" }));
  await screen.findByRole("heading", { name: "Payees" });
  arrive();
  expect(await screen.findByText(/The disk is full\./)).toBeVisible();
  expect(screen.getByRole("img", { name: "An entry was not saved" })).toBeVisible();
});

test("typing in a row begins to change it", async () => {
  const { user, saved } = await open();
  await user.keyboard("{ArrowUp}{ArrowUp}{ArrowRight}{ArrowRight}");
  expect(cell("Corner Shop")).toHaveFocus();
  await user.keyboard("K");
  const field = screen.getByDisplayValue("K");
  expect(field).toHaveFocus();
  await user.keyboard("iosk{Tab}{Tab}{Tab}60{Enter}");
  expect(await screen.findByText("4,940.00")).toBeVisible();
  expect(saved()).toEqual([{
    to: "PUT /api/transactions/2",
    body: {
      account_id: 1, date: "2026-01-05", reference: "7", payee_id: null, payee_name: "Kiosk", comment: "Bread", amount: "-60.00",
      original_currency: null, original_amount: null, rate: null,
      lines: [{ category_id: 1, account_id: null, is_adjustment: false, amount: "-60.00", other_amount: null, comment: "" }], version: 1,
      draft_id: expect.stringMatching(/^[0-9a-f-]{36}$/) as string, confirmed: null,
    },
  }]);
  expect(texts()[0]).toBe("05/01/2026|7|Kiosk|Food|Bread|60.00|||4,940.00");
  expect(screen.getByRole("gridcell", { name: "60.00" })).toHaveFocus();
});

test("a key for dates changes the date of an existing entry", async () => {
  const { user } = await open([shop]);
  await user.keyboard("{ArrowUp}+");
  expect(screen.getByDisplayValue("06/01/2026")).toHaveFocus();
});

test("another payee for an existing entry changes nothing else", async () => {
  const { user } = await open();
  await user.keyboard("{ArrowUp}{ArrowUp}{F2}{Tab}{Tab}{Tab}{Tab}{Tab}{Backspace}"); // the amount is typed again later
  await user.keyboard("{Shift>}{Tab}{Tab}{Tab}{/Shift}Bak{Tab}");
  expect(screen.getByDisplayValue("Bakery")).toBeVisible();
  await new Promise((done) => setTimeout(done, 50));
  expect(texts()[0]).toBe("05/01/2026|7|Bakery|Food|Bread||||4,950.00");
});

test("a second Enter while a change is saved does nothing", async () => {
  const { promise, arrive } = later(null);
  const { user, saved } = await open([shop], { "PUT /api/transactions/2": () => promise });
  await user.keyboard("{ArrowUp}{F2}{Tab}8{Enter}{Enter}");
  arrive();
  await waitFor(() => { expect(screen.queryByDisplayValue("8")).toBeNull(); });
  expect(saved()).toHaveLength(1);
});

test("there is no menu for another row while one is changed", async () => {
  const { user } = await open();
  await user.keyboard("{ArrowUp}{F2}");
  fireEvent.contextMenu(cell("Corner Shop")); // ends the change
  expect(screen.queryByRole("menu", { hidden: true })).toBeNull();
  await waitFor(() => { expect(screen.getByRole("gridcell", { name: "Bakery" })).toBeVisible(); });
  await user.keyboard("{ArrowDown}{F2}{Tab}8");
  fireEvent.contextMenu(cell("Corner Shop"));
  expect(screen.queryByRole("menu", { hidden: true })).toBeNull();
  expect(screen.getByRole("dialog", { name: "Save this entry?" })).toBeVisible();
});

test("a changed row is not left without a decision", async () => {
  const { user, saved } = await open();
  const question = () => within(screen.getByRole("dialog", { name: "Save this entry?" }));
  await user.keyboard("{ArrowUp}{ArrowUp}{ArrowRight}{F2}8");
  await user.keyboard("{ArrowDown}");
  expect(question().getByText("05/01/2026, Corner Shop, 50.00")).toBeVisible();
  await user.keyboard("{Enter}"); // keep editing
  expect(screen.getByDisplayValue("8")).toHaveFocus();

  await user.keyboard("{Escape}");
  await user.click(question().getByRole("button", { name: "Discard" }));
  expect(texts()[0]).toBe("05/01/2026|7|Corner Shop|Food|Bread|50.00|||4,950.00");
  expect(saved()).toEqual([]);

  await user.keyboard("{F2}9{ArrowDown}");
  await user.click(question().getByRole("button", { name: "Save" }));
  await waitFor(() => { expect(texts()[0]).toContain("|9|Corner Shop"); });
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getAllByRole("row", { selected: true })[0]).toHaveTextContent("Bakery"); // where the user wanted to go
});

test("an unchanged row is left without a question", async () => {
  const { user } = await open();
  await user.keyboard("{ArrowUp}{ArrowUp}{Enter}{ArrowDown}");
  expect(screen.queryByRole("dialog")).toBeNull();
  await user.keyboard("{Enter}{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getAllByRole("row", { selected: true })[0]).toHaveTextContent("Bakery");
});

test("a refused change keeps its fields, and the problem is shown at the right one", async () => {
  const refused = { code: "x", title: "Another entry has this reference.", advice: "Type another one.", field: "reference" };
  const { user } = await open([shop], { "PUT /api/transactions/2": () => refusal(422, refused) });
  await user.keyboard("{ArrowUp}{ArrowRight}8{Enter}");
  const field = screen.getByDisplayValue("8");
  await waitFor(() => { expect(field).toBeInvalid(); });
  expect(field).toHaveFocus();
  expect(field).toHaveAccessibleDescription("Another entry has this reference. Type another one.");
  await user.keyboard("0");
  expect(field).toBeValid();
});

test("the new entry stays as it is while another row is changed", async () => {
  const { user } = await open();
  await user.keyboard("{Tab}{Tab}Half Shop{Escape}{ArrowUp}{F2}");
  expect(screen.getByRole("row", { name: "New entry" })).toHaveTextContent("24/01/2026Half Shop");
  expect(newRow().queryAllByRole("textbox")).toEqual([]);
  await user.keyboard("{Escape}{ArrowDown}");
  expect(newRow().getByLabelText("Payee")).toHaveValue("Half Shop");
  expect(newRow().getByLabelText("Payee")).toHaveFocus();
});

test("leaving the page asks for everything that was typed", async () => {
  const { user, saved } = await open();
  await user.keyboard("{Tab}{Tab}Half Shop{Escape}{ArrowUp}{F2}Other");
  await user.click(screen.getByRole("link", { name: "Payees" }));
  const question = () => within(screen.getByRole("dialog", { name: "Save this entry?" }));
  expect(question().getByText("05/01/2026, Other, 20.00")).toBeVisible(); // first the changed row
  await user.click(question().getByRole("button", { name: "Discard" }));
  expect(question().getByText("24/01/2026, Half Shop")).toBeVisible();
  await user.click(question().getByRole("button", { name: "Keep editing" }));
  expect(screen.getByRole("grid")).toBeVisible();
  await user.click(screen.getByRole("link", { name: "Payees" }));
  await user.click(question().getByRole("button", { name: "Discard" }));
  expect(await screen.findByRole("heading", { name: "Payees" })).toBeVisible();
  expect(saved()).toEqual([]);
});

test("a half-typed entry can also be saved while leaving, unless something is wrong with it", async () => {
  const { user, saved } = await open();
  await user.keyboard("{Tab}{Tab}Shop{Tab}{Escape}{Tab}{Tab}5");
  await user.click(screen.getByRole("link", { name: "Payees" }));
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Save" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(newRow().getByLabelText("Category")).toBeInvalid();
  await user.keyboard("Food{Enter}");
  await user.click(screen.getByRole("link", { name: "Payees" }));
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Save" }));
  expect(await screen.findByRole("heading", { name: "Payees" })).toBeVisible();
  expect(saved()).toHaveLength(1);
});

test("an entry of an earlier session is offered, continued and saved", async () => {
  const content = {
    date: "23/01/2026", reference: "", payee: "Lost Shop", comment: "", outgoing: "7", incoming: "",
    original_currency: "", original_amount: "", rate: "",
    lines: [{ text: "Food", category_id: 1, account_id: null, comment: "", amount: "", other_amount: "" }],
  };
  const draft = { id: "11111111-1111-4111-8111-111111111111", account_id: 1, transaction_id: null, version: null, content };
  const { user, saved } = await open([shop], { "GET /api/drafts": [draft, { ...draft, id: "other", account_id: 2 }] });
  expect(screen.getByText("An entry that was not saved:").closest("li")).toHaveTextContent("23/01/2026, Lost Shop, 7");
  expect(screen.getAllByRole("img", { name: "An entry was not saved" })).toHaveLength(2); // the other account has one too
  await user.click(screen.getByRole("button", { name: "Continue" }));
  expect(screen.queryByText("An entry that was not saved:")).toBeNull();
  expect(newRow().getByLabelText("Payee")).toHaveValue("Lost Shop");
  await user.keyboard("{Enter}");
  await waitFor(() => { expect(saved()).toHaveLength(1); });
  expect(saved()[0]?.body).toMatchObject({ request_id: draft.id, payee_name: "Lost Shop", amount: "-7.00" });
});

test("an entry of an earlier session is discarded only after a question", async () => {
  const content = {
    date: "23/01/2026", reference: "", payee: "Lost Shop", comment: "", outgoing: "", incoming: "",
    original_currency: "", original_amount: "", rate: "", lines: [],
  };
  const draft = { id: "22222222-2222-4222-8222-222222222222", account_id: 1, transaction_id: 2, version: 1, content };
  const { user, sent } = await open([shop], { "GET /api/drafts": [draft], [`DELETE /api/drafts/${draft.id}`]: null });
  expect(screen.getByText("A change that was not saved:")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Discard" }));
  await user.click(within(screen.getByRole("dialog", { name: "Discard this entry?" })).getByRole("button", { name: "Discard" }));
  await waitFor(() => { expect(sent).toEqual([{ to: `DELETE /api/drafts/${draft.id}`, body: null }]); });
  expect(screen.queryByText("A change that was not saved:")).toBeNull();
  await waitFor(() => { expect(newRow().getByLabelText("Date")).toHaveFocus(); });
});

test("what is typed is kept as a draft, and saving needs no draft any more", async () => {
  const kept: unknown[] = [];
  const fetched = vi.fn();
  const { user, drafts, saved, answers } = await open();
  const original = globalThis.fetch;
  vi.stubGlobal("fetch", (path: string, options: { method: string; body?: string }) => {
    if (!path.startsWith("/api/drafts/")) return original(path, options);
    fetched(path);
    kept.push(options.body === undefined ? null : JSON.parse(options.body));
    return Promise.resolve(new Response(null, { status: 204 }));
  });
  await user.keyboard("{Tab}{Tab}Shop{Tab}Food{Tab}{Tab}5");
  await waitFor(() => { expect(kept).toHaveLength(1); });
  expect(kept[0]).toMatchObject({ account_id: 1, transaction_id: null, content: { payee: "Shop", outgoing: "5" } });
  await user.keyboard("{Enter}");
  await waitFor(() => { expect(saved()).toHaveLength(1); });
  const number = (saved()[0]?.body as { request_id: string }).request_id;
  expect(fetched).toHaveBeenCalledWith(`/api/drafts/${number}`);
  expect([kept.length, drafts(), Object.keys(answers).length > 0]).toEqual([1, [], true]);
});

test("a discarded entry is not offered again", async () => {
  const { user, drafts } = await open([shop]);
  await user.keyboard("{Tab}{Tab}New");
  await waitFor(() => { expect(drafts()).toEqual(["PUT"]); });
  await user.keyboard("{Escape}{Escape}{ArrowRight}{Enter}");
  await waitFor(() => { expect(drafts()).toEqual(["PUT", "DELETE"]); });
});

test("the menu of a row: duplicate, delete, and the register of the other account", async () => {
  const transfer = row({
    id: 30, transaction_id: 4, payee: null, amount: "-100.00", total: "-100.00",
    lines: [{ category_id: null, account_id: 2, is_adjustment: false, amount: "-100.00", other_amount: null, comment: null }],
  });
  const { user, saved, router } = await open([shop, transfer], {
    "GET /api/accounts/2/register": list([]), "GET /api/accounts/2/columns": null,
  });
  const items = () => screen.getAllByRole("menuitem").map(({ textContent }) => textContent);
  fireEvent.contextMenu(cell("Corner Shop"));
  expect(items()).toEqual([
    "EditEnter", "Split ...Ctrl+S", "Duplicate", "Make recurring ...", "Move up within the day", "Move down within the day", "Delete ...Ctrl+D",
  ]);
  await user.click(screen.getByRole("menuitem", { name: "Duplicate" }));
  expect(newRow().getByLabelText("Payee")).toHaveValue("Corner Shop");
  expect(newRow().getByLabelText("Date")).toHaveValue(TODAY);
  expect(newRow().getByLabelText("Ref")).toHaveValue("");
  expect(newRow().getByLabelText("Date")).toHaveFocus();
  await user.keyboard("{Escape}");
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Discard" }));

  fireEvent.contextMenu(cell("Corner Shop"));
  await user.click(screen.getByRole("menuitem", { name: /Delete/ }));
  const question = within(screen.getByRole("dialog", { name: "Delete the entry?" }));
  expect(question.getByText(/goes to the recycle bin/)).toHaveTextContent("05/01/2026, Corner Shop, 50.00 goes to the recycle bin.");
  await user.click(question.getByRole("button", { name: "Delete" }));
  expect(await screen.findByText("The entry is now in the recycle bin.")).toBeVisible();
  expect(texts()).toEqual(["05/01/2026|||[Bank B]||100.00|||4,900.00"]);
  expect(saved()).toEqual([{ to: "DELETE /api/transactions/2?version=1", body: null }]);

  fireEvent.contextMenu(cell("[Bank B]"));
  expect(items()).toContain('Show in "\u2068Bank B\u2069"');
  await user.click(screen.getByRole("menuitem", { name: /Show in/ }));
  expect(router.state.location.pathname).toBe("/accounts/2");
  expect(router.state.location.state).toEqual({ transactionId: 4 });
});

test("deleting a transfer says from which other register it disappears", async () => {
  const transfer = row({
    id: 30, transaction_id: 2, amount: "-100.00", total: "-100.00",
    lines: [{ category_id: null, account_id: 2, is_adjustment: false, amount: "-100.00", other_amount: null, comment: null }],
  });
  const { user } = await open([transfer]);
  await user.keyboard("{ArrowUp}{Control>}d{/Control}");
  expect(screen.getByRole("dialog")).toHaveTextContent('It also disappears from the register of "\u2068Bank B\u2069".');
});

test("an entry moves up and down within its day", async () => {
  const { user, saved } = await open([shop, bakery], { "POST /api/transactions/3/move": { moved: true } });
  fireEvent.contextMenu(cell("Bakery"));
  await user.click(screen.getByRole("menuitem", { name: "Move up within the day" }));
  await waitFor(() => { expect(saved()).toEqual([{ to: "POST /api/transactions/3/move", body: { account_id: 1, step: -1 } }]); });

  // In another order, "up" would mean something else.
  await user.click(screen.getByRole("columnheader", { name: "Payee" }));
  await waitFor(() => { expect(screen.getByRole("columnheader", { name: "Payee" })).toHaveAttribute("aria-sort"); });
  fireEvent.contextMenu(cell("Bakery"));
  expect(screen.getByRole("menuitem", { name: "Duplicate" })).toBeVisible();
  expect(screen.queryByRole("menuitem", { name: /Move/ })).toBeNull();
});

test("the opening balance leads to the account, and cannot be deleted", async () => {
  const opening = row({ id: 1, transaction_id: 1, kind: "opening_balance", amount: "5000.00", total: "5000.00", lines: [] });
  const { user } = await open([opening]);
  expect(texts()[0]).toContain("Opening balance");
  fireEvent.contextMenu(cell("Opening balance"));
  expect(screen.getAllByRole("menuitem").map(({ textContent }) => textContent)).toEqual(["Edit the account ..."]);
  await user.keyboard("{Escape}{Control>}d{/Control}{Control>}s{/Control}");
  expect(screen.queryByRole("dialog")).toBeNull();
  await user.keyboard("{Enter}");
  expect(screen.getByRole("dialog", { name: "Edit account" })).toBeVisible();
});

test("a card has charges and payments", async () => {
  await open([], { "GET /api/accounts/3/register": list([]), "GET /api/accounts/3/columns": null }, "/accounts/3");
  const names = screen.getAllByRole("columnheader").map(({ textContent }) => textContent);
  expect(names).toEqual(["Date", "Ref", "Payee", "Category", "Comment", "Charge", "Payment", "Clr", "Balance", ""]);
  expect(newRow().getByLabelText("Charge")).toBeVisible();
  expect(screen.getByText("There are no entries.")).toBeVisible();
});

test("a page that stays open overnight begins the next entry with the new day", async () => {
  const { user } = await open();
  vi.setSystemTime(new Date(2026, 0, 25, 8));
  fireEvent.focus(window);
  await waitFor(() => { expect(newRow().getByLabelText("Date")).toHaveValue("25/01/2026"); });
  await user.keyboard("{Tab}7");
  vi.setSystemTime(new Date(2026, 0, 26, 8));
  fireEvent.focus(window);
  expect(newRow().getByLabelText("Date")).toHaveValue("25/01/2026"); // not under the hands of the user
});

test("a question can be answered with the arrow keys", async () => {
  const { user } = await open();
  await user.keyboard("{Tab}{Tab}Shop{Escape}{Escape}");
  const question = within(await screen.findByRole("dialog", { name: "Save this entry?" }));
  const button = (name: string) => question.getByRole("button", { name });
  expect(button("Keep editing")).toHaveFocus();
  await user.keyboard("{ArrowRight}");
  expect(button("Discard")).toHaveFocus();
  await user.keyboard("{ArrowRight}{ArrowRight}");
  expect(button("Keep editing")).toHaveFocus();
  await user.keyboard("{ArrowLeft}{ArrowLeft}{Enter}");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByLabelText("Payee")).toHaveValue("");
});

const question = () => within(screen.getByRole("dialog", { name: "Save this entry?" }));
const answerWith = (user: { click: (element: Element) => Promise<void> }, name: string) =>
  user.click(question().getByRole("button", { name }));
const opening = row({ id: 1, transaction_id: 1, kind: "opening_balance", amount: "5000.00", lines: [] });
const split = row({
  id: 16, transaction_id: 5, payee: "Market", payee_id: 7, amount: "-30.00", total: "-30.00",
  lines: [
    { category_id: 1, account_id: null, is_adjustment: false, amount: "-10.00", other_amount: null, comment: null },
    { category_id: 3, account_id: null, is_adjustment: false, amount: "-20.00", other_amount: null, comment: null },
  ],
});

test("a mistake of the new entry leads to it, also from another row", async () => {
  const { user } = await open();
  await user.keyboard("{Tab}{Tab}Half Shop{Escape}{ArrowUp}");
  await user.click(screen.getByRole("link", { name: "Payees" }));
  await answerWith(user, "Save");
  await waitFor(() => { expect(newRow().getByLabelText("Category")).toHaveFocus(); });
  expect(newRow().getByLabelText("Category")).toBeInvalid();
});

test("a letter never ends up in another field than the one of its column", async () => {
  const { user } = await open([opening, split, shop]);
  await user.keyboard("{ArrowUp}{End}5"); // the balance
  expect(screen.queryByDisplayValue("05/01/2026")).toBeNull();
  expect(cell("9,920.00")).toHaveFocus();

  await user.keyboard("{ArrowUp}{Home}{ArrowRight}{ArrowRight}K");
  const window = within(screen.getByRole("dialog", { name: "Edit entry" }));
  expect(window.getByLabelText("Payee")).toHaveFocus();
  expect(window.getByLabelText("Payee")).toHaveValue("K");
  await user.keyboard("{Escape}{Escape}");
  await user.click(screen.getByRole("button", { name: "Discard" }));
  await waitFor(() => { expect(cell("Market")).toHaveFocus(); });
  await user.keyboard("{ArrowRight}F"); // a split has more than one category
  expect(screen.queryByRole("dialog")).toBeNull();

  await user.keyboard("{ArrowUp}5");
  expect(screen.queryByRole("dialog")).toBeNull();
  await user.keyboard("{Enter}");
  expect(within(screen.getByRole("dialog", { name: "Edit account" })).getByLabelText("Opening balance")).toHaveFocus();
});

test("an emptied category stays empty", async () => {
  const { user } = await open();
  await user.keyboard("{Tab}{Tab}{Tab}Fo{Backspace}{Backspace}{Tab}");
  expect(newRow().getByLabelText("Category")).toHaveValue("");
  await user.keyboard("{Shift>}{Tab}{/Shift}-{Tab}");
  expect(newRow().getByLabelText("Category")).toHaveValue("-");
});

test("keys that are pressed while a change is saved are not lost", async () => {
  const { promise, arrive } = later(null);
  const { user, saved } = await open([shop, bakery], { "PUT /api/transactions/2": () => promise });
  await user.keyboard("{ArrowUp}{ArrowUp}{F2}{Tab}8{Enter}{ArrowDown}{ArrowDown}{Tab}Next Shop");
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByDisplayValue("8")).toHaveFocus(); // still being saved
  arrive();
  await waitFor(() => { expect(newRow().getByLabelText("Payee")).toHaveValue("Next Shop"); });
  expect(newRow().getByLabelText("Payee")).toHaveFocus();
  expect(newRow().getByLabelText("Ref")).toHaveValue("");
  expect(saved()).toHaveLength(1);
});

test("several changes can be typed one after the other without waiting", async () => {
  const [first, second] = [later(null), later(null)];
  const { user, saved } = await open([shop, bakery], {
    "PUT /api/transactions/2": () => first.promise, "PUT /api/transactions/3": () => second.promise,
  });
  await user.keyboard("{ArrowUp}{ArrowUp}{ArrowRight}8{Enter}{ArrowDown}9{Enter}{ArrowDown}{Tab}Shop");
  expect(saved()).toHaveLength(1);
  first.arrive();
  await waitFor(() => { expect(saved()).toHaveLength(2); });
  await new Promise((done) => setTimeout(done, 100));
  expect(screen.getByDisplayValue("9")).toHaveFocus(); // the keys wait once more
  second.arrive();
  await waitFor(() => { expect(newRow().getByLabelText("Payee")).toHaveValue("Shop"); });
  expect(saved().map(({ to, body }) => [to, (body as EntryFields).reference])).toEqual([
    ["PUT /api/transactions/2", "8"], ["PUT /api/transactions/3", "9"],
  ]);
});

test("keys that are pressed while a change is saved are forgotten if it is refused", async () => {
  const { promise, arrive } = later(refusal(422, { code: "x", title: "No.", advice: "Again.", field: "reference" }));
  const { user } = await open([shop], { "PUT /api/transactions/2": () => promise });
  await user.keyboard("{ArrowUp}{ArrowRight}8{Enter}{ArrowDown}{Tab}Next{Escape}");
  arrive();
  await waitFor(() => { expect(screen.getByDisplayValue("8")).toBeInvalid(); });
  await new Promise((done) => setTimeout(done, 50));
  expect(screen.getByDisplayValue("8")).toHaveFocus();
  expect(screen.queryByRole("dialog")).toBeNull();
  await user.keyboard("0");
  expect(screen.getByDisplayValue("80")).toBeValid(); // the keys work again
});

test("a click while a change is saved is done afterwards", async () => {
  const { promise, arrive } = later(null);
  const { user } = await open([shop, bakery], { "PUT /api/transactions/2": () => promise });
  await user.keyboard("{ArrowUp}{ArrowUp}{ArrowRight}8{Enter}");
  await user.click(cell("Bakery"));
  expect(screen.queryByRole("dialog")).toBeNull();
  arrive();
  await waitFor(() => { expect(cell("Bakery")).toHaveFocus(); });
});

test("leaving while a change is saved still asks for the new entry", async () => {
  const { promise, arrive } = later(null);
  const { user, router } = await open([shop], { "PUT /api/transactions/2": () => promise });
  await user.keyboard("{Tab}{Tab}Half Shop{Escape}{ArrowUp}{Home}{ArrowRight}8{Enter}");
  await user.click(screen.getByRole("link", { name: "Payees" }));
  expect(router.state.location.pathname).toBe("/accounts/1");
  arrive();
  await waitFor(() => { expect(question().getByText(/Half Shop/)).toBeVisible(); });
  await answerWith(user, "Discard");
  await waitFor(() => { expect(router.state.location.pathname).toBe("/payees"); });
});

test("a change that fails after the user has left is offered again", async () => {
  const { promise, arrive } = later(refusal(507, { code: "x", title: "The disk is full.", advice: "Nothing was saved." }));
  const { user, sent, answers } = await open([shop], { "PUT /api/transactions/2": () => promise });
  await user.keyboard("{ArrowUp}{ArrowRight}8{Enter}");
  await user.click(screen.getByRole("link", { name: "Payees" }));
  await screen.findByRole("heading", { name: "Payees" });
  answers["GET /api/drafts"] = () =>
    sent.filter(({ to }) => to.startsWith("PUT /api/drafts/")).map(({ to, body }) => ({ id: to.split("/").at(-1), ...(body as object) }));
  arrive();
  expect(await screen.findByText(/The disk is full\./)).toBeVisible();
  expect(await screen.findByRole("img", { name: "An entry was not saved" })).toBeVisible();
});

test("the split window has the suggestion that was highlighted, and begins with what is missing", async () => {
  const { user } = await open();
  const window = () => within(screen.getByRole("dialog", { name: "New entry" }));
  await user.keyboard("{Control>}s{/Control}");
  await waitFor(() => { expect(window().getByLabelText("Payee")).toHaveFocus(); });
  await user.keyboard("{Escape}");
  await waitFor(() => { expect(newRow().getByLabelText("Date")).toHaveFocus(); });
  await user.keyboard("{Tab}{Tab}cor{Control>}s{/Control}");
  await waitFor(() => { expect(window().getByLabelText("Payee")).toHaveValue("Corner Shop"); });
});

test("the copy of a transfer keeps the other account, whichever register it belongs to", async () => {
  const transfer = row({
    id: 30, transaction_id: 4, amount: "-100.00", total: "-100.00", entered_in: 2, line: 1,
    lines: [{ category_id: null, account_id: 1, is_adjustment: false, amount: "-100.00", other_amount: null, comment: null }],
  });
  const { user } = await open([transfer]);
  fireEvent.contextMenu(cell("[Bank B]"));
  await user.click(screen.getByRole("menuitem", { name: "Duplicate" }));
  const window = within(screen.getByRole("dialog", { name: "New entry" }));
  expect(window.getByLabelText("Account")).toHaveDisplayValue("Bank B (ILS)");
  expect(window.getByLabelText("Category or account, line 1")).toHaveValue("[Bank A]");
});

test("the field stays the same one when the changed row moves", async () => {
  const { promise, arrive } = later({ id: 20 });
  const { user, answers } = await open([shop], { "POST /api/transactions": () => promise });
  await user.keyboard("{Tab}{Tab}Early{Tab}Food{Tab}{Tab}1{Enter}{ArrowUp}{Home}{ArrowRight}{ArrowRight}Kio");
  const field = screen.getByDisplayValue("Kio");
  answers["GET /api/accounts/1/register"] = list([row({ id: 40, transaction_id: 20, payee: "Early" }), shop]);
  arrive();
  await waitFor(() => { expect(texts()).toHaveLength(2); });
  await user.keyboard("sk");
  expect(field).toHaveValue("Kiosk");
  expect(field).toHaveFocus();
});

test("the second question begins with its first button again", async () => {
  const { user } = await open();
  await user.keyboard("{Tab}{Tab}Half Shop{Escape}{ArrowUp}{F2}Other");
  await user.click(screen.getByRole("link", { name: "Payees" }));
  await user.keyboard("{ArrowRight}{Enter}"); // discards the change
  expect(question().getByText(/Half Shop/)).toBeVisible();
  expect(question().getByRole("button", { name: "Keep editing" })).toHaveFocus();
});

test("a double click answers only one question", async () => {
  const { user, router } = await open();
  await user.keyboard("{Tab}{Tab}Half Shop{Escape}{ArrowUp}{F2}Other");
  await user.click(screen.getByRole("link", { name: "Payees" }));
  await user.dblClick(question().getByRole("button", { name: "Discard" }));
  fireEvent.click(question().getByRole("button", { name: "Discard" }), { detail: 2 });
  expect(question().getByText(/Half Shop/)).toBeVisible();
  expect(router.state.location.pathname).toBe("/accounts/1");
});

test("a screen reader tells what could not be saved", async () => {
  const { user, container } = await open([shop], {
    "POST /api/transactions": () => refusal(422, { code: "x", title: "No.", advice: "Again." }),
  });
  const region = [...container.querySelectorAll("[aria-live=polite]")].find((one) => one.closest("main") !== null);
  expect(region).toBeEmptyDOMElement();
  await user.keyboard("{Tab}{Tab}New Shop{Tab}Food{Tab}{Tab}5{Enter}");
  await waitFor(() => { expect(region).toHaveTextContent("An entry could not be saved."); });
  expect(within(region as HTMLElement).queryAllByRole("button")).toEqual([]);
});

test("a new entry can be typed before the others are loaded", async () => {
  const { promise, arrive } = later(list([shop])({ limit: "300" }));
  const { user } = await open([], { "GET /api/accounts/1/register": () => promise });
  expect(screen.queryByText("There are no entries.")).toBeNull();
  await user.keyboard("{Tab}{Tab}Quick");
  const field = newRow().getByLabelText("Payee");
  arrive();
  expect(await screen.findByRole("gridcell", { name: "Corner Shop" })).toBeVisible();
  await user.keyboard("ly");
  expect(newRow().getByLabelText("Payee")).toBe(field);
  expect(field).toHaveValue("Quickly");
});

test("a key that leads to an older entry waits until the entries are loaded", async () => {
  const { promise, arrive } = later(list([shop, bakery])({ limit: "300" }));
  const { user } = await open([], { "GET /api/accounts/1/register": () => promise });
  await user.keyboard("{ArrowUp}{ArrowRight}{ArrowRight}Kio");
  expect(newRow().getByLabelText("Date")).toHaveValue(TODAY);
  arrive();
  await waitFor(() => { expect(screen.getByDisplayValue("Kio")).toHaveFocus(); });
  await user.keyboard("sk");
  expect(texts()[1]).toContain("|Kiosk|");
});

test("if the entries cannot be loaded, the keys that waited for them never come back", async () => {
  const { promise, arrive } = later(refusal(503, { code: "x", title: "No.", advice: "Again." }));
  const saving = later(null);
  const { user, answers } = await open([shop], {
    "GET /api/accounts/1/register": () => promise, "PUT /api/transactions/2": () => saving.promise,
  });
  await user.keyboard("{ArrowUp}{ArrowDown}{Tab}{Tab}old");
  arrive();
  await waitFor(() => { expect(screen.queryByRole("grid")).toBeNull(); });
  answers["GET /api/accounts/1/register"] = list([shop]);
  fireEvent.focus(window);
  document.dispatchEvent(new Event("visibilitychange")); // loads again
  await screen.findByRole("gridcell", { name: "Corner Shop" });
  await user.click(cell("Corner Shop"));
  await user.keyboard("{F2}{Shift>}{Tab}{/Shift}8{Enter}{ArrowDown}{Tab}new");
  saving.arrive();
  await waitFor(() => { expect(newRow().getByLabelText("Payee")).toHaveValue("new"); });
});

test("after a discarded entry, the keyboard is at the beginning of the next one", async () => {
  const { user } = await open();
  await user.keyboard("{Tab}{Tab}Shop{Escape}{Escape}");
  await answerWith(user, "Discard");
  await waitFor(() => { expect(newRow().getByLabelText("Date")).toHaveFocus(); });
});

test("leaving the empty search asks nothing", async () => {
  const { user } = await open([shop]);
  await user.keyboard("{ArrowUp}{ArrowRight}8{Control>}f{/Control}{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
  await waitFor(() => { expect(screen.getByDisplayValue("8")).toHaveFocus(); });
});

test("what a payee brings late is marked, so typing replaces it", async () => {
  const { promise, arrive } = later({
    amount: "-50.00", category_ids: [], lines: [{ category_id: 1, account_id: null, is_adjustment: false, amount: "-50.00", other_amount: null, comment: null }],
  });
  const { user } = await open([shop], { "GET /api/accounts/1/remembered": () => promise });
  await user.keyboard("{Tab}{Tab}cor{Tab}");
  expect(newRow().getByLabelText("Category")).toHaveFocus();
  arrive();
  await waitFor(() => { expect(newRow().getByLabelText("Category")).toHaveValue("Food"); });
  await user.keyboard("Car{Tab}");
  expect(newRow().getByLabelText("Category")).toHaveValue("Car");
});

test("a mistake disappears when the payee brings what was missing", async () => {
  const { promise, arrive } = later({
    amount: "-50.00", category_ids: [], lines: [{ category_id: 1, account_id: null, is_adjustment: false, amount: "-50.00", other_amount: null, comment: null }],
  });
  const { user } = await open([shop], { "GET /api/accounts/1/remembered": () => promise });
  await user.keyboard("{Tab}{Tab}cor{Tab}{Enter}"); // too early
  expect(newRow().getByLabelText("Category")).toBeInvalid();
  arrive();
  await waitFor(() => { expect(newRow().getByLabelText("Category")).toHaveValue("Food"); });
  expect(newRow().getByLabelText("Category")).toBeValid();
  expect(problem()).toBe("");
});
