import { screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { Account } from "../../api/client";
import { formatDay, today } from "../../lib/dates";
import { account, type Answers, list, row, show } from "../../test-tools";

const fund: Account = { ...account, name: "Fund", value_state: "old", valued_on: "2026-02-28" };
const stated = row({
  id: 30, transaction_id: 9, version: 4, kind: "valuation", date: "2026-02-28", amount: "2500.00", balance: "5000.00", total: "2500.00",
  lines: [], stated_value: "5000.00", comment: "Statement",
});

function open(more: Answers = {}) {
  return show("/accounts/1", {
    "GET /api/accounts": [fund],
    "GET /api/accounts/1/register": list([stated]),
    "GET /api/accounts/1/valuations/expected": { value: "5100.00", valued_on: "2026-02-28" },
    "POST /api/accounts/1/valuations": { id: 10 },
    "PUT /api/valuations/9": null,
    ...more,
  });
}

test("the growth is shown before a value is saved, and only the value is sent", async () => {
  const { user, sent } = open();
  await user.click(await screen.findByRole("button", { name: "State the value" }));
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByLabelText("Value")).toHaveFocus();
  await user.keyboard("5,350.5");
  expect(await within(dialog).findByText(/The rest is growth of ₪250.50/)).toBeVisible();
  expect(within(dialog).getByText(/With the value of 28\/02\/2026/)).toBeVisible();
  await user.clear(within(dialog).getByLabelText("Value"));
  await user.keyboard("5000");
  expect(await within(dialog).findByText(/a loss of ₪100.00/)).toBeVisible();
  await user.keyboard("{Enter}");
  expect(await screen.findByText("The value was saved.")).toBeVisible();
  expect(sent).toEqual([
    { to: "POST /api/accounts/1/valuations", body: { date: today(), value: "5000.00", comment: "", request_id: expect.any(String) as string } },
  ]);
});

test("a stated value is changed in its own window, and not as a payment", async () => {
  const { user, sent } = open();
  await user.dblClick(await screen.findByRole("gridcell", { name: "Stated value" }));
  const dialog = await screen.findByRole("dialog", { name: "Change the stated value" });
  expect(within(dialog).getByLabelText("At the end of")).toHaveValue("28/02/2026");
  expect(within(dialog).getByLabelText("Comment")).toHaveValue("Statement");
  const value = within(dialog).getByLabelText("Value");
  expect(value).toHaveValue("5000.00"); // without commas, as long as the keyboard is in it
  await user.clear(value);
  await user.type(value, "x{Enter}");
  expect(value).toHaveAccessibleDescription(/Type one amount/);
  await user.clear(value);
  await user.type(value, "5001{Enter}");
  expect(await screen.findByText("The value was changed.")).toBeVisible();
  expect(sent).toEqual([
    { to: "PUT /api/valuations/9", body: { date: "2026-02-28", value: "5001.00", comment: "Statement", version: 4 } },
  ]);
});

test("a value that is old or missing is marked", async () => {
  const other = { ...fund, id: 2, name: "Flat", value_state: "none" as const, valued_on: null };
  show("/accounts", { "GET /api/accounts": [fund, other, { ...account, id: 3, name: "Bank" }] });
  // Before the amount in the currency of the account, and before the one in the base currency.
  expect(await screen.findAllByLabelText(`Estimated: the value was last stated on ${formatDay("2026-02-28")}.`)).toHaveLength(2);
  expect(screen.getAllByLabelText(/no value was stated yet/)).toHaveLength(2);
});

test("the periods without a reliable value are listed", async () => {
  const { user } = open({
    "GET /api/accounts/1/valuations": {
      valuations: [{ transaction_id: 9, version: 4, date: "2026-02-28", value: "5000.00", paid_in: "2500.00", growth: "2500.00", comment: null }],
      unreliable: [
        { state: "none", date_from: "2026-01-05", date_to: "2026-02-27" },
        { state: "old", date_from: "2026-08-29", date_to: "2026-09-10" },
      ],
    },
  });
  await user.click(await screen.findByRole("button", { name: "Values" }));
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText("05/01/2026 to 27/02/2026: no value was stated yet")).toBeVisible();
  expect(within(dialog).getByText(/29\/08\/2026 to 10\/09\/2026: the last value is old/)).toBeVisible();
  expect(within(dialog).getByRole("button", { name: "Change the value of 28/02/2026" })).toBeVisible();
});
