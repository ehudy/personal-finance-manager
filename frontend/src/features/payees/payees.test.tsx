import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { payee, refusal, show } from "../../test-tools";
import { findPayees, MOST_SHOWN } from "./search";

const button = (name: string) => screen.findByRole("button", { name });
/** Names in the sentences of the application have invisible signs around them, because they may be Hebrew. */
const visible = (text: string) => text.replace(/[\u2068\u2069]/g, "");
const shop = payee(1, "Corner Shop", { version: 3, aliases: [{ id: 5, name: "C. Shop" }] });
const bakery = payee(2, "Bakery", { version: 4 });
const old = payee(3, "Old Shop", { is_active: false });

async function chooseInMenu(user: ReturnType<typeof show>["user"], name: string, action: string) {
  await user.click(await button(`Actions for ${name}`));
  await user.click(await screen.findByRole("menuitem", { name: action }));
}

test("finds payees by all their names", () => {
  const names = (search: string) => findPayees([shop, bakery, old], search).shown.map(({ name }) => name);
  expect(names("")).toEqual(["Bakery", "Corner Shop", "Old Shop"]);
  expect(names("c shop")).toEqual(["Corner Shop"]);
});

test("a long list is cut, and says so", async () => {
  const many = Array.from({ length: MOST_SHOWN + 5 }, (_, n) => payee(n + 1, `Shop ${n + 1}`));
  const { user } = show("/payees", { "GET /api/payees": many });
  expect(await screen.findByText("The first 200 of 205 payees. Search to see others.")).toBeVisible();
  expect(screen.getAllByRole("row")).toHaveLength(MOST_SHOWN + 1);
  await user.type(screen.getByRole("searchbox"), "shop 205");
  expect(await screen.findByText("1 payee")).toBeVisible();
});

test("inactive payees are shown only on request", async () => {
  const { user } = show("/payees", { "GET /api/payees": [shop, old] });
  expect(await screen.findByText("1 payee")).toBeVisible();
  await user.click(screen.getByLabelText("Show inactive payees"));
  expect(screen.getByText("2 payees")).toBeVisible();
});

test("a payee that exists already is explained at the name", async () => {
  const problem = {
    code: "payee_exists", title: 'The payee "Corner Shop" already exists.', advice: "", details: [], field: "name",
  };
  const { user } = show("/payees", { "GET /api/payees": [shop], "POST /api/payees": () => refusal(409, problem) });
  await user.click(await button("New payee"));
  await user.type(screen.getByLabelText("Name"), " corner  shop {Enter}");
  await waitFor(() => {
    expect(screen.getByLabelText("Name")).toHaveAccessibleDescription(problem.title);
  });
});

test("merging needs a choice, and sends the versions that the user saw", async () => {
  const { user, sent } = show("/payees", {
    "GET /api/payees": [shop, bakery],
    "POST /api/payees/1/merge": { moved_transactions: 2 },
  });
  await chooseInMenu(user, "Corner Shop", "Merge into another payee ...");
  const merge = await button("Merge");
  const choices = within(screen.getByRole("group", { name: "Merge into" })).getAllByRole("radio");
  expect(choices).toHaveLength(1); // not the payee itself
  expect(choices[0]).not.toBeChecked();
  expect(merge).toBeDisabled();

  await user.click(screen.getByRole("radio", { name: "Bakery" }));
  await user.type(screen.getByLabelText("Search"), "x"); // what cannot be seen is not chosen
  expect(merge).toBeDisabled();
  await user.clear(screen.getByLabelText("Search"));
  await user.click(merge);
  const message = await screen.findByText(/is now another name of/);
  expect(visible(message.textContent)).toBe('"Corner Shop" is now another name of "Bakery". 2 entries were moved.');
  expect(sent).toEqual([{ to: "POST /api/payees/1/merge", body: { version: 3, into_id: 2, into_version: 4 } }]);
});

test("Enter in the search never merges, and inactive payees can be recognized", async () => {
  const { user, sent } = show("/payees", { "GET /api/payees": [shop, bakery, old] });
  await chooseInMenu(user, "Corner Shop", "Merge into another payee ...");
  const choices = within(await screen.findByRole("group", { name: "Merge into" })).getAllByRole("radio");
  expect(choices.map((choice) => choice.closest("label")?.textContent)).toEqual(["Bakery", "Old Shopinactive"]);
  await user.click(screen.getByRole("radio", { name: "Bakery" }));
  await user.type(screen.getByLabelText("Search"), "bak{Enter}");
  expect(screen.getByRole("radio", { name: "Bakery" })).toBeChecked();
  expect(sent).toEqual([]);
});

test("a refused merge is explained, and the dialog stays", async () => {
  const changed = { code: "changed_meanwhile", title: "Changed.", advice: "Begin again.", details: [], field: null };
  const { user } = show("/payees", {
    "GET /api/payees": [shop, bakery],
    "POST /api/payees/1/merge": () => refusal(409, changed),
  });
  await chooseInMenu(user, "Corner Shop", "Merge into another payee ...");
  await user.click(await screen.findByRole("radio", { name: "Bakery" }));
  await user.click(await button("Merge"));
  expect(await screen.findByRole("alert")).toHaveTextContent("Changed.Begin again.");
  await user.click(await button("Cancel"));
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("another name can be removed without losing a typed name", async () => {
  const view = show("/payees", { "GET /api/payees": [shop] });
  view.answers["DELETE /api/payee-aliases/5"] = () => {
    view.answers["GET /api/payees"] = [{ ...shop, aliases: [] }];
    return null;
  };
  await chooseInMenu(view.user, "Corner Shop", "Edit ...");
  await view.user.type(await screen.findByLabelText("Name"), "!");
  await view.user.click(await button("Forget the other name C. Shop"));
  await waitFor(() => {
    expect(screen.queryByText("Other names", { selector: "p" })).toBeNull();
  });
  expect(screen.getByLabelText("Name")).toHaveValue("Corner Shop!");
});
