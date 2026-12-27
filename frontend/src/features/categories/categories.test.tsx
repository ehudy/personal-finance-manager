import { screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { category, refusal, show } from "../../test-tools";

const button = (name: string) => screen.findByRole("button", { name });
const options = (label: string) =>
  within(screen.getByLabelText(label))
    .getAllByRole("option")
    .map((option) => option.textContent);

const food = category(1, "Food");
const all = [
  food,
  category(2, "Groceries", { parent_id: 1 }),
  category(3, "Coffee", { parent_id: 1, is_active: false }),
  category(4, "Salary", { kind: "income" }),
  category(5, "Old", { is_active: false }),
  category(6, "Older", { parent_id: 5 }),
  category(7, "Home"),
];

async function chooseInMenu(user: ReturnType<typeof show>["user"], name: string, action: string) {
  await user.click(await button(`Actions for ${name}`));
  await user.click(await screen.findByRole("menuitem", { name: action }));
}

test("shows both levels, and what is inactive only on request", async () => {
  const { user } = show("/categories", { "GET /api/categories": all });
  const rows = () => screen.getAllByRole("row").map((row) => row.textContent);
  await screen.findByRole("heading", { name: "Categories" });
  expect(rows()).toEqual(["ExpensesActions", "Food", "Groceries", "Home", "IncomeActions", "Salary"]);
  await user.click(screen.getByLabelText("Show inactive categories"));
  expect(rows()).toEqual([
    "ExpensesActions", "Food", "Coffeeinactive", "Groceries", "Home", "Oldinactive", "Older", "IncomeActions", "Salary",
  ]);
});

test("a third level is never offered", async () => {
  const { user } = show("/categories", { "GET /api/categories": all });
  // A subcategory cannot get one of its own ...
  await user.click(await button("Actions for Groceries"));
  expect(screen.queryByRole("menuitem", { name: /subcategory/ })).toBeNull();
  await user.keyboard("{Escape}");
  // ... a new one can only belong to a main category of its kind that is active ...
  await user.click(await button("New category"));
  expect(options("Belongs to")).toEqual(["Nothing, it is a main category", "Food", "Home"]);
  await user.selectOptions(screen.getByLabelText("Kind"), "Income");
  expect(options("Belongs to")).toEqual(["Nothing, it is a main category", "Salary"]);
  await user.click(await button("Cancel"));
  await user.click(await button("Discard"));
  // ... and one with subcategories cannot become a subcategory.
  await chooseInMenu(user, "Food", "Edit ...");
  expect(await screen.findByLabelText("Belongs to")).toBeDisabled();
  expect(screen.getByLabelText("Kind")).toBeDisabled();
});

test("adding a subcategory from the menu of its main category", async () => {
  const { user, sent } = show("/categories", { "GET /api/categories": all, "POST /api/categories": { id: 9 } });
  await chooseInMenu(user, "Food", "Add a subcategory ...");
  await user.type(await screen.findByLabelText("Name"), "Restaurants{Enter}");
  expect(await screen.findByText("The category was created.")).toBeVisible();
  expect(sent).toEqual([
    { to: "POST /api/categories", body: { name: "Restaurants", kind: "expense", parent_id: 1, is_active: true } },
  ]);
});

test("trying another kind does not lose the chosen main category", async () => {
  const { user, sent } = show("/categories", { "GET /api/categories": all, "POST /api/categories": { id: 9 } });
  await user.click(await button("New category"));
  await user.type(screen.getByLabelText("Name"), "Garden");
  await user.selectOptions(screen.getByLabelText("Belongs to"), "Home");
  await user.selectOptions(screen.getByLabelText("Kind"), "Income");
  expect(screen.getByLabelText("Belongs to")).toHaveDisplayValue("Nothing, it is a main category");
  await user.selectOptions(screen.getByLabelText("Kind"), "Expense");
  expect(screen.getByLabelText("Belongs to")).toHaveDisplayValue("Home");
  await user.selectOptions(screen.getByLabelText("Kind"), "Income");
  await user.click(await button("Create"));
  await screen.findByText("The category was created.");
  expect(sent[0]?.body).toMatchObject({ kind: "income", parent_id: null });
});

test("a main category that was deleted in another tab can be replaced", async () => {
  const gone = { code: "parent_unavailable", title: "Choose another one.", advice: "", details: [], field: "parent_id" };
  const { user, sent, answers } = show("/categories", { "GET /api/categories": all });
  await user.click(await button("New category"));
  await user.type(screen.getByLabelText("Name"), "Garden");
  await user.selectOptions(screen.getByLabelText("Belongs to"), "Home");
  answers["GET /api/categories"] = all.filter(({ name }) => name !== "Home");
  answers["POST /api/categories"] = () => refusal(409, gone);
  await user.click(await button("Create"));
  await waitFor(() => {
    expect(screen.getByLabelText("Belongs to")).toHaveAccessibleDescription("Choose another one.");
  });
  expect(screen.getByLabelText("Belongs to")).toHaveDisplayValue("No longer available");
  answers["POST /api/categories"] = { id: 9 };
  await user.selectOptions(screen.getByLabelText("Belongs to"), "Nothing, it is a main category");
  await user.click(await button("Create"));
  await screen.findByText("The category was created.");
  expect(sent.map(({ body }) => (body as { parent_id: number | null }).parent_id)).toEqual([7, null]);
});

test("deactivating sends the category unchanged except for that, and says what happened", async () => {
  const { user, sent, answers } = show("/categories", { "GET /api/categories": all });
  answers["PUT /api/categories/2"] = () => {
    answers["GET /api/categories"] = all.map((one) => (one.id === 2 ? { ...one, is_active: false } : one));
    return null;
  };
  await chooseInMenu(user, "Groceries", "Deactivate");
  expect(await screen.findByText(/no longer offered for new entries/)).toBeVisible();
  expect(screen.queryByText("Groceries")).toBeNull();
  expect(await button("Actions for Home")).toHaveFocus();
  expect(sent).toEqual([
    {
      to: "PUT /api/categories/2",
      body: { name: "Groceries", kind: "expense", parent_id: 1, is_active: false, version: 1 },
    },
  ]);
});
