import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import type { BackupFile, BackupPreview, BackupState, FolderContents } from "../../api/client";
import { later, refusal, show, status } from "../../test-tools";

const button = (name: string | RegExp) => screen.findByRole("button", { name });
const last = { created_at: "2026-03-01T08:30:00", kind: "full", file_name: "PFM-1-full.zip", size_bytes: 12_000 } as const;
const file: BackupFile = {
  name: "PFM-2026-03-01-0830-full.zip", path: "/Volumes/USB/PFM-2026-03-01-0830-full.zip", kind: "full",
  changed_at: "2026-03-01T08:30:00", size_bytes: 12_000,
};
const state: BackupState = {
  reminder: { last, new_entries: 3, is_due: false }, folder: "/Volumes/USB", is_usual_folder: false, is_there: true,
  warnings: [], files: [file],
};
const folder: FolderContents = {
  path: "/Volumes/USB", parent: "/Volumes", folders: [{ name: "Old", path: "/Volumes/USB/Old" }], backups: [file],
  places: [{ name: "Your folder", path: "/Users/me" }, { name: "USB", path: "/Volumes/USB" }],
};
const contents = { accounts: 2, entries: 40, last_date: "2026-02-28", net_worth: "1234.50", base_currency: "ILS", without_rate: [] };
const preview: BackupPreview = {
  id: "a".repeat(64), file_name: file.name, kind: "full", created_at: "2026-03-01T08:30:00", app_version: "0.3.0",
  backup: contents, current: { ...contents, entries: 43, net_worth: null, without_rate: ["USD"] }, new_entries: 3,
};
const due = (new_entries: number, is_due = true) => ({ ...status, backup: { last: null, new_entries, is_due } });

afterEach(() => {
  sessionStorage.clear();
});

test("after ten new entries, every page reminds of a backup until there is one", async () => {
  let current = due(10);
  const made = later(file);
  const { user, sent } = show("/payees", {
    "GET /api/status": () => current,
    "POST /api/backups": async () => {
      const answer = await made.promise;
      current = due(0, false);
      return answer;
    },
  });
  expect(await screen.findByText("10 new entries, and no backup yet.")).toBeVisible();
  await user.click(await button("Back up now"));
  await user.click(await button("Backing up ..."));
  made.arrive();
  expect(await screen.findByText(`The backup is complete and was checked: ${file.name}`)).toBeVisible();
  await waitFor(() => { expect(screen.queryByText(/no backup yet/)).toBeNull(); });
  expect(sent).toEqual([{ to: "POST /api/backups", body: { kind: "full" } }]);
});

test("the reminder can be put off, but the number stays in the sidebar", async () => {
  let current = due(12);
  const { user } = show("/payees", {
    "GET /api/status": () => current,
    "POST /api/backups/later": () => {
      current = due(12, false);
      return null;
    },
  });
  await user.click(await button("Remind me later"));
  await waitFor(() => { expect(screen.queryByRole("button", { name: "Remind me later" })).toBeNull(); });
  expect(screen.getByRole("link", { name: /^Backup \/ Restore\s*12\s*not backed up$/ })).toBeVisible();
});

test("a failed backup is explained, and the reminder stays", async () => {
  const failed = { code: "backup_folder_missing", title: "The backup folder is not there: /Volumes/USB", advice: "Connect its drive." };
  const { user } = show("/payees", { "GET /api/status": due(10), "POST /api/backups": () => refusal(400, failed) });
  await user.click(await button("Back up now"));
  expect(await screen.findByRole("alert")).toHaveTextContent("The backup folder is not there: /Volumes/USB");
  expect(await button("Back up now")).toBeVisible();
});

test("a backup is downloaded, and counts only when all of it has arrived", async () => {
  const content = new Uint8Array([80, 75, 3, 4]);
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", content));
  const checksum = Array.from(digest, (byte) => byte.toString(16).padStart(2, "0")).join("");
  const saved: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    saved.push(this.download);
  });
  Object.assign(URL, { createObjectURL: () => "blob:backup", revokeObjectURL: () => undefined });
  let isCut = true;
  const { user, sent } = show("/backup", {
    "GET /api/backups": state,
    "POST /api/backups/download": () => new Response(isCut ? content.slice(1) : content, {
      headers: { "Content-Disposition": 'attachment; filename="PFM-full.zip"', "X-PFM-Checksum": checksum },
    }),
    "POST /api/backups/downloaded": null,
  });
  await user.click(await button("Download backup"));
  expect(await screen.findByRole("alert")).toHaveTextContent("The backup did not arrive.");
  expect(saved).toEqual([]);
  isCut = false;
  await user.click(await button("Download backup"));
  await waitFor(() => { expect(sent.at(-1)).toEqual({ to: "POST /api/backups/downloaded", body: { checksum } }); });
  expect(saved).toEqual(["PFM-full.zip"]);
});

test("a backup of the folder is downloaded as it is", async () => {
  const saved: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    saved.push(this.download);
  });
  Object.assign(URL, { createObjectURL: () => "blob:backup", revokeObjectURL: () => undefined });
  let size = 5;
  const { user } = show("/backup", {
    "GET /api/backups": state, [`GET /api/backups/files/${file.name}`]: () => new Response(new Uint8Array(size)),
  });
  const download = async () => {
    await user.click(await button(`Actions for ${file.name}`));
    await user.click(screen.getByRole("menuitem", { name: "Download" }));
  };
  await download();
  expect(await screen.findByRole("alert")).toHaveTextContent("The backup did not arrive.");
  expect(saved).toEqual([]);
  size = file.size_bytes;
  await download();
  await waitFor(() => { expect(saved).toEqual([file.name]); });
});

test("the page shows the last backup, the folder and what speaks against it", async () => {
  const warning = "It is on the same disk as your data.";
  show("/backup", { "GET /api/backups": { ...state, is_there: false, files: [], warnings: [warning] } });
  expect(await screen.findByText(/Last backup: 01\/03\/2026, 08:30, complete, 12 KB\. 3 new entries since then\./)).toBeVisible();
  expect(screen.getByText("/Volumes/USB")).toBeVisible();
  expect(screen.getByText(/This folder is not there now/)).toBeVisible();
  expect(screen.getByText(warning)).toBeVisible();
  expect(screen.getByText("There are no backups in the backup folder.")).toBeVisible();
});

test("another folder is chosen in a dialog of the application", async () => {
  const { user, sent } = show("/backup", {
    "GET /api/backups": state,
    "GET /api/folders": (asked) => {
      const { path } = (asked ?? {}) as { path?: string };
      return path === undefined ? folder : { ...folder, path, parent: "/Volumes/USB", folders: [], backups: [] };
    },
    "POST /api/folders": { name: "New", path: "/Volumes/USB/Old/New" },
    "PUT /api/backups/folder": null,
  });
  await user.click(await button("Change ..."));
  const dialog = within(await screen.findByRole("dialog", { name: "Choose the backup folder" }));
  expect(await dialog.findByDisplayValue("/Volumes/USB")).toBeVisible();
  dialog.getByRole("button", { name: "One folder up" }).focus();
  await user.keyboard("{ArrowDown}{Enter}");
  expect(await dialog.findByDisplayValue("/Volumes/USB/Old")).toBeVisible();
  await user.click(dialog.getByRole("button", { name: "New folder" }));
  await user.type(dialog.getByLabelText("Name of the new folder"), "New{Enter}");
  expect(await dialog.findByDisplayValue("/Volumes/USB/Old/New")).toBeVisible();
  await user.click(dialog.getByRole("button", { name: "Use this folder" }));
  await waitFor(() => { expect(screen.queryByRole("dialog")).toBeNull(); });
  expect(sent).toEqual([
    { to: "POST /api/folders", body: { parent: "/Volumes/USB/Old", name: "New" } },
    { to: "PUT /api/backups/folder", body: { folder: "/Volumes/USB/Old/New" } },
  ]);
});

test("a backup is shown next to the current data, and replaces it only after a yes", async () => {
  const reload = vi.fn();
  vi.stubGlobal("location", { pathname: "/backup", reload });
  sessionStorage.setItem("pfm-session", "old");
  const { user, sent } = show("/backup", {
    "GET /api/backups": state, "POST /api/restore/check": preview, "DELETE /api/restore": null,
    "POST /api/restore": { session: "new" },
  });
  await user.click(await button(`Actions for ${file.name}`));
  await user.click(screen.getByRole("menuitem", { name: "Restore ..." }));
  const dialog = await screen.findByRole("dialog", { name: "Replace your data by this backup?" });
  expect(within(dialog).getByRole("row", { name: "Entries 40 43" })).toBeVisible();
  expect(within(dialog).getByRole("row", { name: "Net worth ₪1,234.50 Unknown, no rate for USD" })).toBeVisible();
  expect(within(dialog).getByText(/3 new entries that are in no backup yet/)).toBeVisible();
  await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(sent.map(({ to }) => to)).toEqual(["POST /api/restore/check", "DELETE /api/restore"]);

  await user.click(await button(`Actions for ${file.name}`));
  await user.click(screen.getByRole("menuitem", { name: "Restore ..." }));
  await user.click(await button("Replace my data"));
  await waitFor(() => { expect(reload).toHaveBeenCalledOnce(); });
  expect(sent.at(-1)).toEqual({ to: "POST /api/restore", body: { id: preview.id } });
  expect(sessionStorage.getItem("pfm-session")).toBe("new");
});

test("a damaged file from somewhere else is refused in the dialog", async () => {
  const damaged = { code: "backup_damaged", title: "This backup is damaged or incomplete.", advice: "Nothing was changed." };
  const { user } = show("/backup", {
    "GET /api/backups": { ...state, files: [] }, "GET /api/folders": folder, "POST /api/restore/check": () => refusal(400, damaged),
  });
  await user.click(await button("Choose another file ..."));
  await user.click(await button(new RegExp(file.name)));
  const dialog = within(screen.getByRole("dialog", { name: "Choose a backup" }));
  expect(await dialog.findByRole("alert")).toHaveTextContent("This backup is damaged or incomplete.Nothing was changed.");
});

test("after the page was opened again, it says that the backup was restored", async () => {
  sessionStorage.setItem("pfm-news", "The backup was restored.");
  show("/backup", { "GET /api/backups": state });
  expect(await screen.findByText("The backup was restored.")).toBeVisible();
  expect(sessionStorage.getItem("pfm-news")).toBeNull();
});
