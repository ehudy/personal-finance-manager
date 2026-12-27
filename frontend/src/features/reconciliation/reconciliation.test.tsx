import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { AccountState, Row, Statement } from "../../api/client";
import { account, type Answers, bank, category, later, list, refusal, row, show } from "../../test-tools";

const statement = (more: Partial<Statement> = {}): Statement => ({
  id: 5, account_id: 1, statement_start: "2026-01-01", statement_end: "2026-01-31", opening_balance: "5000.00", closing_balance: "4900.00",
  status: "in_progress", entries: 0, cleared_balance: "5000.00", difference: "-100.00", note: null, adjustment: null,
  completed_at: null, is_latest: false, other_entries: 2, earlier_entries: 0, needed_adjustment: "-100.00", changes: [], ...more,
});
const state = (more: Partial<AccountState> = {}): AccountState => ({
  account_id: 1, open_entries: 2, last: null, in_progress: null, needs_review: 0, ...more,
});
const history = { statements: [], next: { statement_start: "2026-01-05", opening_balance: "5000.00" }, reconciled_balance: "5000.00", changes: [] };

const open = (address: string, more: Answers = {}) => show(address, {
  "GET /api/accounts": [account], "GET /api/categories": [category(1, "Food")], "GET /api/reconciliations": [state()],
  "GET /api/accounts/1/reconciliations": history, "GET /api/reconciliations/5": statement(), ...more,
});
const boxes = () => screen.getAllByRole("checkbox", { name: "On the statement" });

/** A register with two entries of 50.00, whose ticks are remembered like on the server. */
function register() {
  const ticked = new Set<number>();
  const rows = (): Row[] => [21, 22].map((id) =>
    row({ id, transaction_id: id, payee: `Shop ${id}`, clear_status: ticked.has(id) ? "cleared" : "none" }));
  const answers: Answers = {
    "GET /api/accounts/1/register": (content) => list(rows())(content),
    "GET /api/reconciliations/5": () => statement({
      entries: ticked.size, difference: ["-100.00", "-50.00", "0.00"][ticked.size] ?? "",
    }),
  };
  const take = (body: unknown) => {
    const { is_cleared, posting_ids } = body as { is_cleared: boolean; posting_ids: number[] | null };
    for (const id of posting_ids ?? [21, 22]) if (is_cleared) ticked.add(id); else ticked.delete(id);
    return null;
  };
  return { answers, take };
}

test("lists the accounts, and begins a statement where the last one ended", async () => {
  const { user, sent, router } = open("/reconciliation", { "POST /api/accounts/1/reconciliations": { id: 5 } });
  expect(await screen.findByRole("cell", { name: "never" })).toBeVisible();
  await user.click(screen.getByRole("button", { name: "New statement for Bank A" }));
  const dialog = within(await screen.findByRole("dialog"));
  expect(dialog.getByLabelText("The statement begins on")).toHaveValue("05/01/2026");
  expect(dialog.getByLabelText("Closing date")).toHaveFocus();
  await user.click(dialog.getByRole("button", { name: "Start" }));
  expect(dialog.getByLabelText("Closing date")).toBeInvalid();
  await user.type(dialog.getByLabelText("Closing date"), "31/1/26");
  await user.type(dialog.getByLabelText("Closing balance (ILS)"), "4,900");
  await user.clear(dialog.getByLabelText("Previous reconciled balance (ILS)"));
  await user.type(dialog.getByLabelText("Previous reconciled balance (ILS)"), "4990");
  expect(dialog.getByText(/₪10.00 more than this balance/)).toBeVisible();
  await user.click(dialog.getByRole("button", { name: "Start" }));
  await waitFor(() => { expect(router.state.location.pathname).toBe("/reconciliation/1/5"); });
  expect(sent).toEqual([{
    to: "POST /api/accounts/1/reconciliations",
    body: { statement_start: "2026-01-05", statement_end: "2026-01-31", opening_balance: "4990.00", closing_balance: "4900.00" },
  }]);
});

test("a debt is explained with its sign", async () => {
  const { user } = open("/reconciliation", { "GET /api/account-types": [{ ...bank, ledger_class: "liability" }] });
  await user.click(await screen.findByRole("button", { name: "New statement for Bank A" }));
  expect(await screen.findByText(/What you owe, with a minus sign/)).toBeVisible();
});

test("ticks are shown at once, and those that follow go together", async () => {
  const { answers, take } = register();
  const slow = later(null);
  let count = 0;
  const { user, sent } = open("/reconciliation/1/5", {
    ...answers,
    "PUT /api/reconciliations/5/ticks": async (body) => {
      count += 1;
      if (count === 1) await slow.promise;
      return take(body);
    },
  });
  await waitFor(() => { expect(boxes()).toHaveLength(2); });
  const [one, two] = boxes() as [HTMLElement, HTMLElement];
  await user.click(one);
  expect(one).toBeChecked(); // the server has not answered yet
  await user.click(two);
  await user.keyboard(" "); // taken back with the keyboard, which is in the same row
  await user.keyboard(" ");
  expect(sent).toHaveLength(1);
  expect(screen.getByRole("button", { name: "Complete" })).toHaveAttribute("aria-disabled", "true");
  slow.arrive();
  await waitFor(() => { expect(sent).toHaveLength(2); });
  expect(sent.map(({ body }) => body)).toEqual([
    { is_cleared: true, posting_ids: [21] }, { is_cleared: true, posting_ids: [22] },
  ]);
  expect(await screen.findByText("₪0.00")).toBeVisible();
  for (const box of boxes()) expect(box).toBeChecked();
});

test("a tick that was refused is not shown any more", async () => {
  const { answers } = register();
  const { user } = open("/reconciliation/1/5", {
    ...answers,
    "PUT /api/reconciliations/5/ticks": refusal(409, { code: "changed_meanwhile", title: "The state has changed.", advice: "" }),
  });
  await waitFor(() => { expect(boxes()).toHaveLength(2); });
  await user.click(boxes()[0] ?? document.body);
  expect(await screen.findByText("The state has changed.")).toBeVisible();
  await waitFor(() => { expect(boxes()[0]).not.toBeChecked(); });
});

test("everything is ticked together, and the statement is completed with what the user sees", async () => {
  const { answers, take } = register();
  const { user, sent, router } = open("/reconciliation/1/5", {
    ...answers, "PUT /api/reconciliations/5/ticks": take, "POST /api/reconciliations/5/complete": null,
  });
  await waitFor(() => { expect(boxes()).toHaveLength(2); });
  await user.click(screen.getByRole("button", { name: "Tick all" }));
  expect(await screen.findByText("₪0.00")).toBeVisible();
  await waitFor(() => { expect(screen.getByRole("button", { name: "Complete" })).not.toHaveAttribute("aria-disabled"); });
  await user.click(screen.getByRole("button", { name: "Complete" }));
  await waitFor(() => { expect(router.state.location.pathname).toBe("/reconciliation/1"); });
  expect(sent.map(({ body }) => body)).toEqual([{ is_cleared: true, posting_ids: null }, { difference: "0.00", note: null, adjustment: null }]);
});

test("a difference needs a reason", async () => {
  const { answers } = register();
  const { user, sent } = open("/reconciliation/1/5", { ...answers, "POST /api/reconciliations/5/complete": null });
  await user.click(await screen.findByRole("button", { name: "Complete" }));
  expect(screen.getByRole("radio", { name: "Continue reconciliation" })).toBeChecked();
  await user.click(screen.getByRole("button", { name: "Continue" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Complete" }));
  await user.click(screen.getByRole("radio", { name: "Complete with a documented discrepancy" }));
  await user.click(screen.getByRole("button", { name: "Complete with the discrepancy" }));
  expect(screen.getByLabelText("Reason for the difference")).toBeInvalid();
  expect(sent).toEqual([]);
  await user.type(screen.getByLabelText("Reason for the difference"), "A fee");
  await user.click(screen.getByRole("button", { name: "Complete with the discrepancy" }));
  const body = { difference: "-100.00", note: "A fee", adjustment: null };
  await waitFor(() => { expect(sent).toEqual([{ to: "POST /api/reconciliations/5/complete", body }]); });
});

test("an adjustment is shown first, and made only with a reason and an agreement", async () => {
  const { answers } = register();
  const { user, sent } = open("/reconciliation/1/5", { ...answers, "POST /api/reconciliations/5/complete": null });
  await user.click(await screen.findByRole("button", { name: "Complete" }));
  await user.click(screen.getByRole("radio", { name: "Create a balance adjustment and complete" }));
  const proposal = within(screen.getByRole("dialog"));
  expect(proposal.getByText("31/01/2026")).toBeVisible();
  expect(proposal.getByText("Reconciliation adjustment")).toBeVisible();
  await user.type(screen.getByLabelText("Reason for the adjustment"), "Unknown");
  await user.click(screen.getByRole("button", { name: "Create and complete" }));
  expect(screen.getByRole("alert")).toHaveTextContent("Confirm the change of the register first.");
  expect(sent).toEqual([]);
  await user.click(screen.getByRole("checkbox", { name: /^Add this entry to the register/ }));
  await user.click(screen.getByRole("button", { name: "Create and complete" }));
  const body = { difference: "-100.00", note: "Unknown", adjustment: "-100.00" };
  await waitFor(() => { expect(sent).toEqual([{ to: "POST /api/reconciliations/5/complete", body }]); });
});

test("an adjustment that is no longer needed can be removed", async () => {
  const adjustment = { transaction_id: 9, date: "2026-01-31", amount: "-100.00", reason: "Unknown" };
  const { user, sent } = open("/reconciliation/1/5", {
    "GET /api/reconciliations/5": statement({ adjustment, difference: "100.00", needed_adjustment: "0.00" }),
    "GET /api/accounts/1/register": list([row()]), "POST /api/reconciliations/5/complete": null,
  });
  expect(await screen.findByRole("link", { name: "reconciliation adjustment" })).toHaveAttribute("href", "/accounts/1");
  await user.click(screen.getByRole("button", { name: "Complete" }));
  await user.click(screen.getByRole("radio", { name: "Remove the adjustment and complete" }));
  await user.click(screen.getByRole("checkbox", { name: /recycle bin/ }));
  await user.click(screen.getByRole("button", { name: "Remove and complete" }));
  await waitFor(() => { expect(sent.map(({ body }) => body)).toEqual([{ difference: "100.00", note: "Unknown", adjustment: "0.00" }]); });
});

test("a completed statement shows its entries, and only the last one can be opened again", async () => {
  const done = statement({ status: "completed", difference: "0.00", is_latest: true, completed_at: "2026-02-01T10:00:00" });
  const { user, sent } = open("/reconciliation/1/5", {
    "GET /api/reconciliations/5": done, "GET /api/accounts/1/register": list([row({ clear_status: "reconciled", payee: "Corner Shop" })]),
    "POST /api/reconciliations/5/reopen": null,
  });
  expect(await screen.findByText("Corner Shop")).toBeVisible();
  expect(screen.queryByRole("checkbox")).toBeNull();
  await user.click(screen.getByRole("button", { name: "Open again" }));
  await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Open again" }));
  await waitFor(() => { expect(sent.map(({ to }) => to)).toEqual(["POST /api/reconciliations/5/reopen"]); });
});

test("saving a reconciled entry asks first, and sends the answer of the user", async () => {
  const problem = {
    code: "reconciled", title: "This entry is reconciled with a statement of your bank.", advice: "Nothing is changed yet.",
    details: ["The statement up to 31/01/2026 has to be checked again."], confirmation: "abc",
  };
  const { user, sent } = open("/accounts/1", {
    "GET /api/accounts/1/register": list([row({ clear_status: "reconciled", payee: "Corner Shop", payee_id: null })]),
    "PUT /api/transactions/2": (body) => ((body as { confirmed: string | null }).confirmed === "abc" ? null : refusal(409, problem)),
  });
  expect(await screen.findByText("Reconciled")).toBeInTheDocument();
  await user.keyboard("{ArrowUp}{F2}{Tab}{Tab}{Tab}{Tab}Bread{Enter}");
  const question = await screen.findByRole("dialog", { name: "Change a reconciled entry?" });
  await user.click(within(question).getByRole("button", { name: "Change nothing" }));
  expect(screen.getByDisplayValue("Bread")).toBeVisible(); // nothing that was typed is lost
  await user.click(screen.getByDisplayValue("Bread"));
  await user.keyboard("{Enter}");
  await user.click(await screen.findByRole("button", { name: "Save anyway" }));
  await waitFor(() => { expect(screen.queryByDisplayValue("Bread")).toBeNull(); });
  const changes = sent.filter(({ to }) => to.startsWith("PUT /api/transactions"));
  expect(changes.map(({ body }) => (body as { confirmed: string | null }).confirmed)).toEqual([null, null, "abc"]);
});
