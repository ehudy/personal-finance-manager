import type { QueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { type Draft, type DraftFields, dropDraft, keepDraft } from "../../api/client";
import { draftsQuery } from "../../api/queries";

/**
 * Keeps on the server what is typed but not saved, so that it is still there after the browser was closed. If that
 * fails, nothing is said: what was typed is still on the screen, and saving it will explain the problem.
 */

/** A moment after the last key, so that not every letter is sent. */
const DELAY = 500;

let waiting: { id: string; fields: DraftFields; timer: ReturnType<typeof setTimeout> } | null = null;
let sending: Promise<unknown> = Promise.resolve();
/** The drafts that belong to something on the screen of this tab. */
const ownDrafts = new Set<string>();

function send(isClosing = false) {
  if (waiting === null) return;
  const { id, fields, timer } = waiting;
  clearTimeout(timer);
  waiting = null;
  ownDrafts.add(id);
  const keep = () => keepDraft(id, fields).catch(() => null);
  // One after the other, so that an older text never replaces a newer one. A page that is closed cannot wait.
  sending = isClosing ? Promise.all([sending, keep()]) : sending.then(keep);
}

window.addEventListener("pagehide", () => {
  send(true);
});
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden") send(true);
});

function keepSoon(id: string, fields: DraftFields) {
  if (waiting?.id === id) clearTimeout(waiting.timer);
  else send(); // the last letters of another entry
  waiting = { id, fields, timer: setTimeout(send, DELAY) };
}

function forget(id: string) {
  if (waiting?.id === id) {
    clearTimeout(waiting.timer);
    waiting = null;
  }
  ownDrafts.delete(id);
}

/**
 * Call it right before an entry is saved, which also removes its draft on the server. Until then, the draft stays, so
 * the entry is always in one of both places. Afterwards, nothing more is sent for it.
 */
export async function settleDraft(client: QueryClient, id: string): Promise<void> {
  let last;
  do {
    last = sending;
    await last;
  } while (last !== sending);
  forget(id);
  removeFromScreen(client, id); // the browser could have loaded it in the meantime
}

/** Its fields are no longer on the screen, so it has to be offered again. */
export function releaseDraft(client: QueryClient, id: string) {
  ownDrafts.delete(id);
  void client.invalidateQueries({ queryKey: draftsQuery.queryKey });
}

/** Keeps it at once, for example because it could not be saved. */
export async function keepNow(id: string, fields: DraftFields): Promise<void> {
  keepSoon(id, fields);
  send();
  await sending;
}

/** What was typed is not wanted any more. */
export async function discardDraft(client: QueryClient, id: string): Promise<void> {
  const isKept = ownDrafts.has(id);
  forget(id);
  if (!isKept) return;
  await sending;
  removeFromScreen(client, id);
  await dropDraft(id).catch(() => null); // then it is offered again, which harms nobody
}

const removeFromScreen = (client: QueryClient, id: string) => {
  client.setQueryData(draftsQuery.queryKey, (drafts: Draft[] | undefined) => drafts?.filter((draft) => draft.id !== id));
};

/** The user continues with a draft of an earlier time, or discards it. From now on, it belongs to this tab. */
export function adoptDraft(client: QueryClient, id: string) {
  ownDrafts.add(id);
  removeFromScreen(client, id);
}

/** What has to be offered. What is typed in this tab is already on its screen. */
export const forgottenDrafts = (drafts: readonly Draft[]) => drafts.filter(({ id }) => !ownDrafts.has(id));

/** Keeps the draft up to date while the user types. `fields` is null as long as nothing worth keeping was typed. */
export function useDraft(client: QueryClient, id: string, fields: DraftFields | null, isPaused: boolean) {
  useEffect(() => {
    if (isPaused) return;
    if (fields !== null) keepSoon(id, fields);
    else void discardDraft(client, id);
  }, [client, id, fields, isPaused]);
}
