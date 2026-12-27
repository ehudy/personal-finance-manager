import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { Occurrence, RecurringState, Schedule } from "../../api/client";
import { formatDay, moveDay, today } from "../../lib/dates";
import { account, category, list, payee, row, show, status } from "../../test-tools";
import { describeDistance, describeRhythm } from "./rhythm";

const now = today();
const day = (days: number) => moveDay(now, days < 0 ? "-" : "+", now, Math.abs(days)) ?? now;
const rent: Schedule = {
  id: 1, version: 3, account_id: 1, payee_id: 5, payee: "Landlord", reference: null, comment: "Flat 3", currency_code: "ILS",
  amount: "-4500.00", lines: [{ category_id: 1, account_id: null, is_adjustment: false, amount: "-4500.00", other_amount: null, comment: null }],
  start_date: "2026-01-31", unit: "month", interval: 1, end_date: null, times: null, is_variable: false, is_automatic: true,
  remind_days: 3, status: "active", next_date: day(2), entered: 2,
};
const power: Schedule = {
  ...rent, id: 2, payee_id: 6, payee: "Electric company", comment: null, amount: "-380.00", is_variable: true, is_automatic: false,
  interval: 2, lines: [{ category_id: 2, account_id: null, is_adjustment: false, amount: "-380.00", other_amount: null, comment: null }],
};
const one = (schedule: Schedule, date: string, more: Partial<Occurrence> = {}): Occurrence => ({
  key: `00000000-0000-8000-8000-${date.replaceAll("-", "").padStart(12, "0")}`, schedule_id: schedule.id, due_date: date, date,
  amount: schedule.amount, comment: schedule.comment, state: "upcoming", is_changed: false, is_soon: false, problem: null,
  transaction_id: null, is_deleted: false, ...more,
});
const state = (more: Partial<RecurringState> = {}): RecurringState => ({
  schedules: [rent, power], waiting: [], upcoming: [], unseen: [], ...more,
});
const household = {
  "GET /api/accounts": [account], "GET /api/categories": [category(1, "Rent"), category(2, "Electricity")],
  "GET /api/payees": [payee(5, "Landlord"), payee(6, "Electric company")],
  "GET /api/accounts/1/remembered": { amount: null, lines: [], category_ids: [] },
  "GET /api/schedules/dates": { passed: 0, next: ["2027-01-31", "2027-02-28"] },
};
const table = (name: string) => screen.findByRole("table", { name });
const line = async (name: string, text: string | RegExp) => within(await table(name)).getByRole("row", { name: text });

test("a rhythm and a distance in words", () => {
  expect(describeRhythm({ unit: "month", interval: 3 })).toBe("Quarterly");
  expect(describeRhythm({ unit: "day", interval: 10 })).toBe("Every 10 days");
  expect([0, 1, -1, 5, -5].map((days) => describeDistance(day(days), now))).toEqual([
    "today", "tomorrow", "yesterday", "in 5 days", "5 days ago",
  ]);
});

test("what waits is entered, corrected or skipped", async () => {
  const waiting = [one(rent, day(-1), { state: "waiting", problem: "The category is inactive." }), one(power, day(-2), { state: "waiting" })];
  const { user, sent } = show("/recurring", {
    ...household, "GET /api/schedules": state({ waiting }), "GET /api/status": { ...status, recurring: { waiting: 2, unseen: 0, soon: 0 } },
    [`POST /api/schedules/1/dates/${day(-1)}/entry`]: { id: 9 }, [`PUT /api/schedules/2/dates/${day(-2)}/skipped`]: null,
    "POST /api/transactions": { id: 10 },
  });
  expect(await screen.findByRole("link", { name: /^Recurring transactions\s*2\s*waiting for approval$/ })).toBeVisible();
  const landlord = await line("Waiting for your approval", /Landlord/);
  expect(landlord).toHaveTextContent("Not entered automatically. The category is inactive.");
  await user.click(within(landlord).getByRole("button", { name: "Enter" })); // a fixed amount needs no window
  expect(sent.at(-1)).toEqual({ to: `POST /api/schedules/1/dates/${day(-1)}/entry`, body: null });

  // An estimate is corrected first. The entry is saved under the number of its date, so it cannot be entered twice.
  await user.click(within(await line("Waiting for your approval", /Electric company/)).getByRole("button", { name: "Enter ..." }));
  const dialog = await screen.findByRole("dialog", { name: "Enter the recurring transaction" });
  const amount = within(dialog).getByLabelText("Withdrawal");
  expect(amount).toHaveValue("380.00");
  expect(amount).toHaveFocus();
  await user.keyboard("412.30{Enter}");
  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  expect(sent.find(({ to }) => to === "POST /api/transactions")?.body).toMatchObject({
    request_id: waiting[1]?.key, date: day(-2), amount: "-412.30", payee_id: 6,
    lines: [{ category_id: 2, amount: "-412.30" }],
  });

  await user.click(within(await line("Waiting for your approval", /Electric company/)).getByRole("button", { name: /Actions/ }));
  await user.click(screen.getByRole("menuitem", { name: "Skip" }));
  await waitFor(() => { expect(sent.at(-1)).toEqual({ to: `PUT /api/schedules/2/dates/${day(-2)}/skipped`, body: { skipped: true } }); });
});

test("closing the window of a date asks only after a change", async () => {
  const { user } = show("/recurring", { ...household, "GET /api/schedules": state({ waiting: [one(power, now, { state: "waiting" })] }) });
  const open = async () => { await user.click(await screen.findByRole("button", { name: "Enter ..." })); };
  await open();
  await user.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
  await open();
  await user.keyboard("1{Escape}");
  await user.click(within(await screen.findByRole("dialog", { name: "Discard the changes?" })).getByRole("button", { name: "Discard" }));
  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
});

test("one date gets another day and amount", async () => {
  const { user, sent } = show("/recurring", {
    ...household, "GET /api/schedules": state({ upcoming: [one(rent, day(2), { is_soon: true })] }),
    [`PUT /api/schedules/1/dates/${day(2)}`]: null,
  });
  const next = await line("Coming", /Landlord/);
  expect(next).toHaveTextContent("in 2 days");
  await user.click(within(next).getByRole("button", { name: /Actions/ }));
  await user.click(screen.getByRole("menuitem", { name: "Change this date ..." }));
  const dialog = await screen.findByRole("dialog", { name: `Change the date ${formatDay(day(2))}` });
  await user.clear(within(dialog).getByLabelText("Amount in ILS"));
  await user.type(within(dialog).getByLabelText("Amount in ILS"), "4650");
  await user.keyboard("{Enter}");
  await waitFor(() => {
    expect(sent.at(-1)).toEqual({
      to: `PUT /api/schedules/1/dates/${day(2)}`, body: { date: day(2), amount: "-4650.00", comment: "Flat 3" },
    });
  });
});

test("the user is told on every page what was entered, until it was seen", async () => {
  const seen = { ...status, recurring: { waiting: 0, unseen: 1, soon: 0 } };
  const unseen = [one(rent, now, { state: "entered", transaction_id: 7 })];
  const { user, sent } = show("/payees", {
    ...household, "GET /api/status": seen, "GET /api/schedules": state({ unseen }), "POST /api/schedules/seen": null,
  });
  expect(await screen.findByText(/One recurring transaction was entered automatically/)).toBeVisible();
  await user.click(screen.getByRole("link", { name: "Show" }));
  expect(within(await line("Entered automatically", /Landlord/)).getByRole("link", { name: "Show in the register" })).toHaveAttribute("href", "/accounts/1");
  expect(screen.queryByText(/One recurring transaction was entered/)).toBeNull();
  await user.click(screen.getByRole("button", { name: "OK, I have seen it" }));
  expect(sent).toEqual([{ to: "POST /api/schedules/seen", body: { keys: [unseen[0]?.key] } }]);
});

test("an entry of a register becomes a monthly one", async () => {
  const { user, sent } = show("/accounts/1", {
    ...household, "GET /api/accounts/1/register": list([row({ date: "2026-01-31", payee_id: 5, payee: "Landlord" })]),
    "GET /api/schedules/dates": { passed: 2, next: ["2026-04-30"] }, "POST /api/schedules": { id: 3 },
  });
  await user.pointer({ keys: "[MouseRight]", target: await screen.findByText("Landlord") });
  await user.click(await screen.findByRole("menuitem", { name: "Make recurring ..." }));
  const dialog = await screen.findByRole("dialog", { name: "New recurring transaction" });
  expect(within(dialog).getByLabelText("First date")).toHaveValue("31/01/2026");
  expect(within(dialog).queryByLabelText("Paid in")).toBeNull(); // different each time
  expect(await within(dialog).findByText("Next: 30/04/2026")).toBeVisible();
  await user.click(within(dialog).getByLabelText("Also enter the 2 dates that have already passed"));
  await user.selectOptions(within(dialog).getByLabelText("Ends"), "After a number of times");
  await user.clear(within(dialog).getByLabelText("Number of times"));
  await user.click(within(dialog).getByRole("button", { name: "Save" }));
  expect(within(dialog).getByText("A number from 1 to 10000.")).toBeVisible();
  await user.type(within(dialog).getByLabelText("Number of times"), "6");
  await user.click(within(dialog).getByRole("button", { name: "Save" }));
  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  expect(sent.find(({ to }) => to === "POST /api/schedules")?.body).toMatchObject({
    account_id: 1, date: "2026-01-31", amount: "-50.00", payee_id: 5, unit: "month", interval: 1, times: 6, end_date: null,
    is_variable: false, is_automatic: true, remind_days: 3, entered_until: "2026-01-31",
  });
});

test("an amount that varies waits for approval unless the user decides otherwise", async () => {
  const { user, sent } = show("/recurring", { ...household, "GET /api/schedules": state(), "PUT /api/schedules/1": null });
  await user.click(await screen.findByRole("button", { name: "Actions for Landlord" }));
  await user.click(screen.getByRole("menuitem", { name: "Change ..." }));
  const dialog = await screen.findByRole("dialog", { name: "Change the recurring transaction" });
  const onDate = within(dialog).getByLabelText("On its date");
  expect(onDate).toHaveDisplayValue("Enter it automatically");
  await user.selectOptions(within(dialog).getByLabelText("Amount"), "Varies, this is an estimate");
  expect(onDate).toHaveDisplayValue("Wait for my approval");
  await user.selectOptions(onDate, "Enter it automatically");
  expect(within(dialog).getByText(/The estimate will be entered/)).toBeVisible();
  await user.selectOptions(within(dialog).getByLabelText("Repeats"), "Custom ...");
  await user.clear(within(dialog).getByLabelText("Every"));
  await user.type(within(dialog).getByLabelText("Every"), "10");
  await user.selectOptions(within(dialog).getByLabelText("Unit"), "days");
  await user.click(within(dialog).getByRole("button", { name: "Save" }));
  await waitFor(() => {
    expect(sent.at(-1)).toMatchObject({
      to: "PUT /api/schedules/1", body: { version: 3, date: "2026-01-31", unit: "day", interval: 10, is_variable: true, is_automatic: true },
    });
  });
});

test("a recurring transaction is paused, ended or deleted", async () => {
  const { user, sent } = show("/recurring", {
    ...household, "GET /api/schedules": state({ schedules: [rent] }), "PUT /api/schedules/1/status": null, "DELETE /api/schedules/1": null,
  });
  const choose = async (item: string) => {
    await user.click(await screen.findByRole("button", { name: "Actions for Landlord" }));
    await user.click(screen.getByRole("menuitem", { name: item }));
  };
  await choose("Pause");
  await waitFor(() => { expect(sent.at(-1)).toEqual({ to: "PUT /api/schedules/1/status", body: { version: 3, status: "paused" } }); });
  await choose("End ...");
  await user.click(await screen.findByRole("button", { name: "End it" }));
  await waitFor(() => { expect(sent.at(-1)).toEqual({ to: "PUT /api/schedules/1/status", body: { version: 3, status: "cancelled" } }); });
  await choose("Delete ...");
  expect(await screen.findByText("The 2 entries that came from it stay in your accounts.")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Delete" }));
  await waitFor(() => { expect(sent.at(-1)?.to).toMatch(/^DELETE \/api\/schedules\/1/); });
});
