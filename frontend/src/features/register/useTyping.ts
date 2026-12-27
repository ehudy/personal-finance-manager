import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useIsDialogOpen } from "../../components/dialogs";
import { notify } from "../../components/Notices";
import { formatDay, today } from "../../lib/dates";
import { discardDraft, releaseDraft } from "./drafts";
import { useSaving } from "./save";
import { beginNew, type EntryState, refused, useEntry } from "./useEntry";

interface Reactions {
  /** The fields are free for something else. */
  onFree: () => void;
  onSaved: (transactionId: number) => void;
  /** Something has to be corrected first. */
  onRefused: (state: EntryState) => void;
}

/**
 * What is typed in a list of entries: always a new entry, and sometimes above it the change of an existing one. The
 * first new entry belongs to this account, and each of the next ones to the same as the one before.
 */
export function useTyping(accountId: number) {
  const client = useQueryClient();
  const isDialogOpen = useIsDialogOpen(); // then the window takes care of the draft
  const [fresh, setFresh] = useState(() => beginNew(accountId, today()));
  const [change, setChange] = useState<EntryState | null>(null);
  const { save, saveInBackground, isSaving } = useSaving();
  const isShown = useRef(true);

  // The next entry begins with the date of the last one, because older ones often follow each other. Null is today.
  const lastDay = useRef<string | null>(null);
  const beginNext = () => {
    setFresh(beginNew(fresh.accountId, lastDay.current ?? today()));
  };

  useEffect(() => {
    /** The page was open overnight. */
    const renew = () => {
      setFresh((old) => {
        const isUntouched = old.entry === old.start && lastDay.current === null;
        return isUntouched && old.entry.date !== formatDay(today()) ? { ...beginNew(old.accountId, today()), id: old.id } : old;
      });
    };
    window.addEventListener("focus", renew);
    isShown.current = true;
    return () => {
      window.removeEventListener("focus", renew);
      isShown.current = false;
    };
  }, []);

  const current = change ?? fresh;
  const editor = useEntry(
    current,
    (update) => {
      if (change === null) setFresh(update);
      else if (!isSaving) setChange((old) => old && update(old));
    },
    isDialogOpen,
  );

  return {
    fresh,
    change,
    /** What the keyboard writes into: the change, or the new entry. */
    current,
    editor,
    isSaving,
    setFresh,
    setChange,

    /** The new entry was saved in the window. */
    goOnAfter: (day: string) => {
      lastDay.current = day === today() ? null : day;
      beginNext();
    },

    discard: () => {
      void discardDraft(client, current.id);
      if (change === null) beginNext();
      else setChange(null);
    },

    /**
     * Saves what is typed now. A new entry is saved in the background, so the next one can be typed at once. A
     * change keeps its fields until it is saved.
     */
    submit: async ({ onFree, onSaved, onRefused }: Reactions) => {
      if (isSaving) return;
      const result = editor.read();
      if ("mistakes" in result) {
        onRefused({ ...current, mistakes: result.mistakes });
        return;
      }
      const { id, accountId, target, entry } = current;
      const job = { id, accountId, target, entry, fields: result.fields };
      try {
        if (target === null) {
          lastDay.current = result.fields.date === today() ? null : result.fields.date;
          beginNext();
          onFree();
          onSaved(await saveInBackground(job));
        } else {
          const number = await save(job);
          setChange(null);
          onSaved(number);
          onFree();
        }
      } catch (problem) {
        if (target !== null) {
          const state = refused(current, problem as Error);
          setChange(state);
          onRefused(state);
        } // a new entry is now listed below the register
        if (!isShown.current) {
          notify(problem as Error);
          if (target !== null) releaseDraft(client, id);
        }
      }
    },
  };
}
