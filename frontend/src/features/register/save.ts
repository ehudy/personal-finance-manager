import {
  mutationOptions, type QueryClient, useMutation, useMutationState, useQueryClient,
} from "@tanstack/react-query";
import { changeEntry, createEntry, type EntryFields, type EntryText } from "../../api/client";
import { loadAgain } from "../../api/queries";
import { useConsent } from "./Consent";
import { keepNow, settleDraft } from "./drafts";

/** What is being typed: a new entry, or a change of an existing one. */
export interface Typed {
  /** The number of the request, so that a new entry is never saved twice. It is also the number of the draft. */
  id: string;
  accountId: number;
  /** The entry that is changed, in the state in which it was when that began. Null for a new one. */
  target: { transactionId: number; version: number } | null;
  entry: EntryText;
}

export const draftOf = ({ accountId, target, entry }: Typed) => ({
  account_id: accountId, transaction_id: target?.transactionId ?? null, version: target?.version ?? null, content: entry,
});

type Job = Typed & { fields: EntryFields; confirmed?: string | null };

/**
 * Saves an entry and returns its number. If that fails, what was typed is kept as a draft. Entries are saved one
 * after the other, in the order in which they were typed. It is finished when everything on the screen is up to date.
 */
const saving = (client: QueryClient, place: "background" | "foreground") =>
  mutationOptions({
    mutationKey: ["save entry", place],
    scope: { id: "save entry" },
    gcTime: place === "background" ? Infinity : 0, // one that failed is still shown
    mutationFn: async (job: Job): Promise<number> => {
      const { id, target, fields, confirmed = null } = job;
      await settleDraft(client, id);
      try {
        if (target === null) return (await createEntry({ ...fields, request_id: id })).id;
        await changeEntry(target.transactionId, { ...fields, version: target.version, draft_id: id, confirmed });
        return target.transactionId;
      } catch (problem) {
        await keepNow(id, draftOf(job));
        throw problem;
      }
    },
    onSettled: () => loadAgain(client),
  });

/**
 * A new entry is saved in the background, so the user can already type the next one. A change is saved while the user
 * waits, because the same fields have to show what is wrong. For a reconciled entry, the user is asked first.
 */
export function useSaving() {
  const client = useQueryClient();
  const withConsent = useConsent();
  const background = useMutation(saving(client, "background"));
  const foreground = useMutation(saving(client, "foreground"));
  return {
    saveInBackground: background.mutateAsync,
    save: (job: Job) => withConsent((confirmed) => foreground.mutateAsync({ ...job, confirmed })),
    isSaving: foreground.isPending,
  };
}

export interface Failed {
  typed: Typed;
  problem: Error;
  /** Forgets the attempt, because the user continues with the entry or does not want it any more. */
  forget: () => void;
}

/** New entries that could not be saved. The user had already begun with the next one. */
export function useFailed(): Failed[] {
  const cache = useQueryClient().getMutationCache();
  return useMutationState({
    filters: { mutationKey: ["save entry", "background"], status: "error" },
    select: (mutation): Failed => ({
      typed: mutation.state.variables as Job,
      problem: mutation.state.error as Error,
      forget: () => {
        cache.remove(mutation);
      },
    }),
  });
}
