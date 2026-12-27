import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { bank, refusal, show, status } from "../../test-tools";

afterEach(() => {
  vi.unstubAllGlobals();
});

const button = (name: string) => screen.findByRole("button", { name });
const own = { ...bank, id: 9, name: "Loans", ledger_class: "liability", is_system: false, in_use: false, subtypes: [] };

test("shows the version and the state of the database", async () => {
  show("/settings");
  expect(await screen.findByText("1.2.3")).toBeVisible();
  expect(screen.getByText("04/03/2026, 10:20")).toBeVisible();
  expect(screen.getByText("03/02/2026, 29 KB, structure 0001")).toBeVisible();
  expect(screen.getByText("/Users/דוגמה/My data")).toHaveAttribute("dir", "ltr");
  expect(screen.getByText(/None yet/)).toBeVisible();
});

test("shows the last safety copy and its reason", async () => {
  const copy = { created_at: "2026-05-06T07:08:00", reason: "update" };
  show("/settings", { "GET /api/status": { ...status, last_safety_copy: copy } });
  expect(await screen.findByText("06/05/2026, 07:08, before an update of the application")).toBeVisible();
});

test("checking the data shows every problem", async () => {
  const result = { problems: [] as string[], checked_at: "2026-05-06T07:08:00" };
  const { user } = show("/settings", { "POST /api/check": () => result });
  await user.click(await button("Check my data now"));
  expect(await screen.findByText("No problems were found on 06/05/2026, 07:08.")).toBeVisible();
  result.problems = ["Transaction 5 does not balance.", "Account 3 has no opening balance."];
  await user.click(await button("Check my data now"));
  const alert = await screen.findByRole("alert");
  expect(within(alert).getAllByRole("listitem").map((item) => item.textContent)).toEqual(result.problems);
  expect(screen.queryByText(/No problems were found/)).toBeNull();
});

test("a predefined type can only be hidden, an own one can be changed and deleted", async () => {
  const { user, sent } = show("/settings", {
    "GET /api/account-types": [bank, own],
    "PUT /api/account-types/1": null,
  });
  const actions = async (name: string) => {
    await user.click(await button(`Actions for ${name}`));
    return screen.getAllByRole("menuitem").map((item) => item.textContent);
  };
  expect(await actions("Loans")).toEqual(["Edit ...", "Add a subtype ...", "Hide from new accounts", "Delete ..."]);
  await user.keyboard("{Escape}");
  expect(await actions("Bank accounts")).toEqual(["Add a subtype ...", "Hide from new accounts"]);
  await user.click(screen.getByRole("menuitem", { name: "Hide from new accounts" }));
  expect(sent).toEqual([
    {
      to: "PUT /api/account-types/1",
      body: { name: "Bank accounts", ledger_class: "asset", behavior: "standard", version: 1, is_active: false },
    },
  ]);
});

test("a debt cannot contain securities", async () => {
  const { user, sent } = show("/settings", { "POST /api/account-types": { id: 10 } });
  await user.click(await button("New account type"));
  await user.type(screen.getByLabelText("Name"), "Loans");
  await user.selectOptions(screen.getByLabelText("How it is kept"), "Entries and securities");
  await user.selectOptions(screen.getByLabelText("What it is"), "Something you owe");
  const ways = within(screen.getByLabelText("How it is kept")).getAllByRole("option");
  expect(ways.map((way) => way.textContent)).toEqual(["Entries", "Value from statements"]);
  // Trying it does not lose what was chosen before.
  await user.selectOptions(screen.getByLabelText("What it is"), "Something you own");
  expect(screen.getByLabelText("How it is kept")).toHaveDisplayValue("Entries and securities");
  await user.selectOptions(screen.getByLabelText("What it is"), "Something you owe");
  expect(screen.getByLabelText("How it is kept")).toHaveDisplayValue("Entries");
  await user.click(await button("Create"));
  expect(await screen.findByText("The account type was created.")).toBeVisible();
  expect(sent).toEqual([
    {
      to: "POST /api/account-types",
      body: { name: "Loans", ledger_class: "liability", behavior: "standard", is_active: true },
    },
  ]);
});

test("the choice to show archived accounts is stored", async () => {
  const { user, sent } = show("/settings", { "PUT /api/settings": null });
  await user.click(await screen.findByLabelText("Show archived accounts"));
  expect(sent).toEqual([{ to: "PUT /api/settings", body: { show_archived: true } }]);
});

test("the application can be stopped", async () => {
  const { user, sent } = show("/settings", { "POST /api/stop": { stopping: true } });
  await user.click(await button("Stop the application"));
  expect(await screen.findByRole("dialog", { name: "The application was stopped" })).toBeVisible();
  expect(sent).toMatchObject([{ to: "POST /api/stop" }]);
});

test("the user decides after how long it stops", async () => {
  const { user, sent } = show("/settings", { "PUT /api/settings": null });
  const choice = await screen.findByLabelText("Stop when nobody uses it");
  expect(choice).toHaveDisplayValue("After 20 minutes");
  expect(within(choice).getAllByRole("option").map((option) => option.textContent)).toEqual([
    "After 10 minutes", "After 20 minutes", "After 30 minutes", "After 60 minutes", "Never",
  ]);
  await user.selectOptions(choice, "Never");
  expect(sent).toEqual([{ to: "PUT /api/settings", body: { stop_after_minutes: 0 } }]);
});

test("everything is deleted only after typing RESET", async () => {
  const reload = vi.fn();
  vi.stubGlobal("location", { pathname: "/settings", reload });
  const { user, sent, answers } = show("/settings", {
    "POST /api/reset": () => refusal(400, { code: "backup_folder_missing", title: "The drive is missing.", advice: "Connect it." }),
  });
  await user.click(await button("Reset all data ..."));
  const dialog = await screen.findByRole("dialog", { name: "Delete all data and begin again?" });
  expect(dialog).toHaveTextContent("a complete backup is made and checked");
  await user.type(within(dialog).getByLabelText("Type RESET to confirm"), "reset{Enter}");
  expect(within(dialog).getByText("Type RESET in capital letters.")).toBeVisible();
  expect(sent).toEqual([]);
  await user.clear(within(dialog).getByLabelText("Type RESET to confirm"));
  await user.type(within(dialog).getByLabelText("Type RESET to confirm"), "RESET");
  await user.click(within(dialog).getByRole("button", { name: "Delete all data" }));
  expect(await within(dialog).findByText("The drive is missing.")).toBeVisible();
  expect(reload).not.toHaveBeenCalled();
  answers["POST /api/reset"] = { session: "new key", backup: "/Backups/PFM-1.zip" };
  await user.click(within(dialog).getByRole("button", { name: "Delete all data" }));
  await waitFor(() => {
    expect(reload).toHaveBeenCalledOnce();
  });
  expect(sent.at(-1)).toEqual({ to: "POST /api/reset", body: { typed: "RESET" } });
  expect(sessionStorage.getItem("pfm-session")).toBe("new key");
  expect(sessionStorage.getItem("pfm-news")).toContain("/Backups/PFM-1.zip");
});

test("the demo is reset with its own button", async () => {
  show("/settings", { "GET /api/status": { ...status, environment: "demo" } });
  expect(await screen.findByText(/a button of its own for this/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Reset all data ..." })).toBeNull();
});

const release = {
  version: "1.3.0", published_at: "2026-06-07T10:00:00Z", page: "https://github.com/example/project/releases/tag/v1.3.0",
  is_newer: true,
  file: {
    name: "personal-finance-manager-1.3.0-windows-x86_64.zip", size_bytes: 36_000_000,
    address: "https://github.com/example/project/releases/download/v1.3.0/file.zip",
    // the checksum of "abc"
    sha256: "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
  },
};

test("a newer version is offered with its file, which is compared before it is opened", async () => {
  const { user, sent } = show("/settings", { "POST /api/updates/check": { newest: release } });
  const check = await button("Check for updates");
  expect(screen.getByText(/nothing about you or your data is sent/)).toBeVisible();
  expect(sent).toEqual([]); // only when the button is pressed
  await user.click(check);
  expect(await screen.findByText("Version 1.3.0 is available,")).toBeVisible();
  const download = screen.getByRole("link", { name: `Download ${release.file.name}` });
  expect(download).toHaveAttribute("href", release.file.address);
  expect(screen.getByRole("link", { name: "What is new" })).toHaveAttribute("href", release.page);
  expect(screen.getByText(/double-click "Set up" in the new folder/)).toBeVisible();
  const file = screen.getByLabelText("The downloaded file:");
  await user.upload(file, new File(["abcd"], release.file.name));
  expect(await screen.findByText(/Do not open it/)).toBeVisible();
  await user.upload(file, new File(["abc"], release.file.name));
  expect(await screen.findByText("This is the published file, complete and unchanged.")).toBeVisible();
  expect(screen.queryByText(/Do not open it/)).toBeNull();
  expect(sent).toHaveLength(1); // the file itself goes nowhere
});

test("other answers to the question for a new version", async () => {
  const { user, answers } = show("/settings", { "POST /api/updates/check": { newest: { ...release, is_newer: false } } });
  const ask = async () => { await user.click(await button("Check for updates")); };
  await ask();
  expect(await screen.findByText("You have the newest version.")).toBeVisible();
  answers["POST /api/updates/check"] = { newest: null };
  await ask();
  expect(await screen.findByText("No version has been published there yet.")).toBeVisible();
  answers["POST /api/updates/check"] = { newest: { ...release, file: null } };
  await ask();
  expect(await screen.findByText(/There is no package for this computer/)).toBeVisible();
  answers["POST /api/updates/check"] = {
    newest: { ...release, file: { ...release.file, name: "personal-finance-manager-1.3.0-macos-aarch64.dmg", sha256: null } },
  };
  await ask();
  expect(await screen.findByText(/drag "Personal Finance Manager" onto "Applications"/)).toBeVisible();
  expect(screen.getByText(/No checksum was published/)).toBeVisible();
  answers["POST /api/updates/check"] = () =>
    refusal(502, { code: "updates_unavailable", title: "GitHub could not be reached.", advice: "Check the connection." });
  await ask();
  expect(await screen.findByText("GitHub could not be reached.")).toBeVisible();
  expect(screen.queryByText(/No checksum was published/)).toBeNull();
});
