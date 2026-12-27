import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { Draft, DraftFields } from "../../api/client";
import { draftsQuery, newQueryClient } from "../../api/queries";
import { adoptDraft, discardDraft, forgottenDrafts, keepNow, settleDraft, useDraft } from "./drafts";
import { newEntry } from "./entry";

const client = newQueryClient();
const typed = (payee: string): DraftFields => ({
  account_id: 1, transaction_id: null, version: null, content: { ...newEntry("2026-01-05"), payee },
});
const stored = (id: string): Draft => ({ id, ...typed(id) }) as Draft;

let sent: string[] = [];
let arrive: (() => void)[] = [];

/** The server answers only when the test wants it. */
beforeEach(() => {
  vi.useFakeTimers();
  [sent, arrive] = [[], []];
  vi.stubGlobal("fetch", vi.fn((path: string, { method, body }: { method: string; body?: string }) => {
    const payee = body === undefined ? "" : ` ${(JSON.parse(body) as DraftFields).content.payee}`;
    sent.push(`${method} ${path.replace("/api/drafts/", "")}${payee}`);
    return new Promise((resolve) => {
      arrive.push(() => { resolve(new Response(null, { status: 204 })); });
    });
  }));
});
afterEach(() => {
  vi.useRealTimers();
});

const answer = async () => {
  arrive.shift()?.();
  await vi.advanceTimersByTimeAsync(0);
};
const type = (id: string) => {
  const { rerender, unmount } = renderHook(
    ({ fields, isPaused }: { fields: DraftFields | null; isPaused: boolean }) => { useDraft(client, id, fields, isPaused); },
    { initialProps: { fields: null as DraftFields | null, isPaused: false } },
  );
  return {
    text: (payee: string) => { rerender({ fields: typed(payee), isPaused: false }); },
    empty: () => { rerender({ fields: null, isPaused: false }); },
    pause: (payee: string) => { rerender({ fields: typed(payee), isPaused: true }); },
    unmount,
  };
};

test("a draft is kept a moment after the last key", async () => {
  const { text } = type("a");
  text("S");
  await vi.advanceTimersByTimeAsync(400);
  text("Shop");
  await vi.advanceTimersByTimeAsync(400);
  expect(sent).toEqual([]);
  await vi.advanceTimersByTimeAsync(100);
  expect(sent).toEqual(["PUT a Shop"]);
  await answer();
  await vi.advanceTimersByTimeAsync(5000);
  expect(sent).toHaveLength(1);
});

test.each(["pagehide", "visibilitychange"])("nothing is lost when the page is closed (%s)", async (name) => {
  type("b").text("Shop");
  const isHidden = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  (name === "pagehide" ? window : document).dispatchEvent(new Event(name));
  expect(sent).toEqual(["PUT b Shop"]);
  await answer();
  isHidden.mockRestore();
});

test("an older text never replaces a newer one", async () => {
  const { text } = type("c");
  text("One");
  await vi.advanceTimersByTimeAsync(500);
  text("Two");
  await vi.advanceTimersByTimeAsync(500);
  expect(sent).toEqual(["PUT c One"]); // the second one waits for the answer
  await answer();
  expect(sent).toEqual(["PUT c One", "PUT c Two"]);
  await answer();
});

test("the last letters of an entry are kept when the user begins with another one", async () => {
  type("d").text("First");
  type("e").text("Second");
  expect(sent).toEqual([]);
  await vi.advanceTimersByTimeAsync(0);
  expect(sent).toEqual(["PUT d First"]);
  await answer();
  await vi.advanceTimersByTimeAsync(500);
  expect(sent).toEqual(["PUT d First", "PUT e Second"]);
  await answer();
});

test("before an entry is saved, its draft has arrived, and nothing is sent for it afterwards", async () => {
  const { text, unmount } = type("f");
  text("One");
  await vi.advanceTimersByTimeAsync(500);
  text("Two");
  let isSettled = false;
  void settleDraft(client, "f").then(() => { isSettled = true; });
  await vi.advanceTimersByTimeAsync(0);
  expect(isSettled).toBe(false); // the first one is still on its way
  client.setQueryData(draftsQuery.queryKey, [stored("f")]); // the browser loaded it just now
  await answer();
  expect(isSettled).toBe(true);
  expect(forgottenDrafts(client.getQueryData(draftsQuery.queryKey) ?? [])).toEqual([]); // and must not offer it
  unmount();
  await vi.advanceTimersByTimeAsync(5000);
  expect(sent).toEqual(["PUT f One"]);
});

test("an emptied entry removes its draft, but only if there is one", async () => {
  const { text, empty } = type("g");
  text("Shop");
  empty();
  await vi.advanceTimersByTimeAsync(5000);
  expect(sent).toEqual([]);
  text("Shop");
  await vi.advanceTimersByTimeAsync(500);
  await answer();
  empty();
  await vi.advanceTimersByTimeAsync(0);
  expect(sent).toEqual(["PUT g Shop", "DELETE g"]);
  await answer();
});

test("while a window takes care of the draft, the row below it does nothing", async () => {
  const { pause } = type("h");
  pause("Shop");
  await vi.advanceTimersByTimeAsync(5000);
  expect(sent).toEqual([]);
});

test("a draft is offered only until somebody continues with it", async () => {
  client.setQueryData(draftsQuery.queryKey, [stored("old"), stored("older")]);
  const offered = () => forgottenDrafts(client.getQueryData(draftsQuery.queryKey) ?? []).map(({ id }) => id);
  expect(offered()).toEqual(["old", "older"]);
  adoptDraft(client, "old");
  expect(offered()).toEqual(["older"]);
  client.setQueryData(draftsQuery.queryKey, [stored("old"), stored("older")]); // loaded again
  expect(offered()).toEqual(["older"]);
  void discardDraft(client, "old");
  await vi.advanceTimersByTimeAsync(0);
  expect(sent).toEqual(["DELETE old"]);
  await answer();
});

test("what could not be saved is kept at once", async () => {
  const kept = keepNow("i", typed("Shop"));
  await vi.advanceTimersByTimeAsync(0);
  expect(sent).toEqual(["PUT i Shop"]);
  await answer();
  await expect(kept).resolves.toBeUndefined();
});
