import { QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { ApiProblem } from "../api/client";
import { newQueryClient } from "../api/queries";
import { account, bank, cards, refusal, show, status } from "../test-tools";
import { App } from "./App";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function open(connection: Promise<unknown>) {
  return act(async () => {
    render(
      <QueryClientProvider client={newQueryClient()}>
        <App connection={connection} />
      </QueryClientProvider>,
    );
    await connection;
  });
}

test("a used key is explained and nothing is asked with it", async () => {
  vi.stubGlobal("fetch", vi.fn());
  await open(Promise.resolve(new ApiProblem({ code: "x", title: "This link was already used.", advice: "Start it." })));
  expect(screen.getByRole("alert")).toHaveTextContent("This link was already used.Start it.");
  expect(fetch).not.toHaveBeenCalled();
});

test.each([
  ["a page from before a restart", "an old key", "This page is no longer connected.The application was started again"],
  ["a copied address or another tab", null, "This page is not connected.Open the application with its shortcut."],
])("explains %s", async (_, key, expected) => {
  if (key !== null) sessionStorage.setItem("pfm-session", key);
  const problem = { code: "no_session", title: "What the server says.", advice: "It cannot know the reason." };
  vi.stubGlobal("fetch", vi.fn(() => Promise.resolve(refusal(401, problem))));
  await open(Promise.resolve(null));
  expect(await screen.findByRole("alert")).toHaveTextContent(expected);
});

test("explains that the application is not running", async () => {
  vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))));
  await open(Promise.resolve(null));
  expect(await screen.findByRole("alert")).toHaveTextContent("The application is not running.");
});

test("one page that fails leaves the others usable", async () => {
  const problem = { code: "internal_error", title: "Something went wrong here.", advice: "See the log." };
  const { user, answers } = show("/payees", { "GET /api/payees": () => refusal(500, problem) });
  expect(await screen.findByRole("heading", { name: "This page cannot be shown" })).toBeVisible();
  expect(screen.getByRole("alert")).toHaveTextContent(problem.title);
  await user.click(screen.getByRole("link", { name: "Categories" }));
  expect(await screen.findByRole("heading", { name: "Categories" })).toBeVisible();
  // It is not given up: coming back tries again.
  answers["GET /api/payees"] = [];
  await user.click(screen.getByRole("link", { name: "Payees" }));
  expect(await screen.findByRole("heading", { name: "Payees" })).toBeVisible();
});

test("old data is never shown silently when it could not be loaded again", async () => {
  const problem = { code: "database_damaged", title: "The database is damaged.", advice: "Read the guide." };
  const { user, answers } = show("/settings", { "GET /api/accounts": [account], "PUT /api/settings": null });
  await user.click(await screen.findByLabelText("Show archived accounts"));
  expect(screen.queryByText(/may be out of date/)).toBeNull();
  answers["GET /api/accounts"] = () => refusal(500, problem);
  await user.click(await screen.findByLabelText("Show archived accounts"));
  const banner = await screen.findByText(/may be out of date/);
  expect(banner).toHaveTextContent(`${problem.title} ${problem.advice} What you see may be out of date.`);
  expect(screen.getByRole("link", { name: /Bank A/ })).toBeVisible();
  // It can also be read while a dialog is open.
  await user.click(screen.getByRole("button", { name: "New account type" }));
  expect(banner.closest("[aria-hidden]")).toBeNull();
  expect(screen.queryByRole("link", { name: /Bank A/ })).toBeNull();
  await user.keyboard("{Escape}");
  answers["GET /api/accounts"] = [account];
  await user.click(await screen.findByLabelText("Show archived accounts"));
  await vi.waitFor(() => {
    expect(screen.queryByText(/may be out of date/)).toBeNull();
  });
});

test("coming back from another window loads the data again", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  const { answers } = show("/accounts", { "GET /api/accounts": [account] });
  await screen.findByRole("heading", { name: "Accounts" });
  answers["GET /api/accounts"] = [{ ...account, name: "Renamed there" }];
  vi.setSystemTime(Date.now() + 2000); // what is younger than a second is not loaded again
  window.dispatchEvent(new Event("focus"));
  expect(await screen.findAllByRole("link", { name: /Renamed there/ })).not.toHaveLength(0);
});

test("the keyboard reaches the content without passing the whole sidebar", async () => {
  const { user } = show("/accounts", { "GET /api/accounts": [account] });
  await screen.findByRole("heading", { name: "Accounts" });
  expect(document.body).toHaveFocus();
  await user.tab();
  expect(screen.getByRole("button", { name: "Skip to the content" })).toHaveFocus();
  await user.keyboard("{Enter}");
  expect(screen.getByRole("main")).toHaveFocus();

  screen.getByRole("main").scrollTop = 100;
  screen.getByRole("link", { name: "Payees" }).focus();
  await user.keyboard("{Enter}");
  await screen.findByRole("heading", { name: "Payees" });
  expect(screen.getByRole("main")).toHaveFocus();
  expect(screen.getByRole("main").scrollTop).toBe(0);
  await user.tab();
  expect(screen.getByRole("button", { name: "New payee" })).toHaveFocus();
});

test("an unknown address is explained", async () => {
  show("/transactions/1");
  expect(await screen.findByRole("heading", { name: "This page does not exist" })).toBeVisible();
});

test.each(["development", "test"])("the %s version cannot be mistaken for the real one", async (environment) => {
  show("/", { "GET /api/status": { ...status, environment } });
  expect(await screen.findByText(/does not contain your real data/)).toHaveTextContent(environment);
});

test("the demo says so on every page, and can be reset after a question", async () => {
  const reload = vi.fn();
  vi.stubGlobal("location", { pathname: "/accounts", reload });
  const { user, sent } = show("/accounts", {
    "GET /api/status": { ...status, environment: "demo" }, "POST /api/demo/reset": { session: "new key" },
  });
  expect(await screen.findByRole("heading", { name: "Accounts" })).toBeVisible(); // a new page closes dialogs
  expect(screen.getByText("Demo mode.")).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Reset the demo ..." }));
  expect(sent).toEqual([]);
  const dialog = await screen.findByRole("dialog", { name: "Bring back the original demo data?" });
  await user.click(within(dialog).getByRole("button", { name: "Reset the demo" }));
  await waitFor(() => {
    expect(reload).toHaveBeenCalledOnce();
  });
  expect(sent).toMatchObject([{ to: "POST /api/demo/reset" }]);
  expect(sessionStorage.getItem("pfm-news")).toMatch(/original data/);
});

test("the real version has no such line", async () => {
  show("/accounts");
  expect(await screen.findByRole("heading", { name: "Accounts" })).toBeVisible();
  expect(screen.queryByText(/does not contain your real data/)).toBeNull();
  expect(screen.queryByText("Demo mode.")).toBeNull();
});

test("the sidebar groups accounts by type, adds them in the base currency and hides no money", async () => {
  show("/", {
    "GET /api/accounts": [
      { ...account, id: 1, name: "Bank B", balance: "0.10", base_balance: "0.10" },
      { ...account, id: 2, name: "bank a", balance: "0.20", base_balance: "0.20", is_favorite: true },
      { ...account, id: 3, name: "Dollars", balance: "7.00", base_balance: "25.55", currency_code: "USD" },
      { ...account, id: 4, name: "Card", balance: "-420.00", base_balance: "-420.00", account_type_id: cards.id },
      { ...account, id: 5, name: "Closed", balance: "12.34", base_balance: "12.34", is_archived: true },
      { ...account, id: 6, name: "Closed and empty", balance: "0.00", base_balance: "0.00", currency_code: "USD", is_archived: true },
    ],
    "GET /api/account-types": [bank, cards, { ...bank, id: 3, name: "Cash" }],
  });
  const sidebar = await screen.findByRole("navigation", { name: "Accounts with balances" });
  const sections = within(sidebar).getAllByRole("heading").map((heading) => heading.parentElement?.textContent);
  expect(sections).toEqual([
    "Favoritesbank a₪0.20",
    "Bank accounts₪25.85bank a₪0.20Bank B₪0.10Dollars$7.00",
    "Credit cards-₪420.00Card-₪420.00",
    "Archived, hidden₪12.34",
    "Total-₪381.81",
  ]);
});
