import { useQuery, useQueryClient, useSuspenseQuery } from "@tanstack/react-query";
import type { MouseEvent, ReactNode } from "react";
import { draftsQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { ConfirmDialog, Dialog, DialogBody, DialogButtons } from "../../components/Dialog";
import { useClose, useDialogs } from "../../components/dialogs";
import { adoptDraft, discardDraft, forgottenDrafts } from "./drafts";
import { type Typed, useFailed } from "./save";
import { describe } from "./Shown";
import { beginWith, type EntryState, refused, sentence } from "./useEntry";

interface UnsavedDialogProps {
  /** Which entry it is. */
  what: string;
  onKeep: () => void;
  onDiscard: () => void;
  onSave: () => void;
}

/** The second click of a double click means the same as the first, and not the next question in the same place. */
const once = (action: () => void) => (event: MouseEvent) => {
  if (event.detail < 2) action();
};

/** Asks what becomes of a typed entry before the user leaves it. */
export function UnsavedDialog({ what, onKeep, onDiscard, onSave }: UnsavedDialogProps) {
  return (
    <Dialog title="Save this entry?" onClose={onKeep}>
      <DialogBody>
        <p>
          <bdi>{what}</bdi>
        </p>
        <p className="mt-1">What you typed has not been saved yet.</p>
      </DialogBody>
      <DialogButtons>
        <Button onClick={onKeep}>Keep editing</Button>
        <Button look="danger" onClick={once(onDiscard)}>
          Discard
        </Button>
        <Button look="primary" onClick={once(onSave)}>
          Save
        </Button>
      </DialogButtons>
    </Dialog>
  );
}

function DiscardDialog({ what, onDiscard }: { what: string; onDiscard: () => void }) {
  const close = useClose();
  return (
    <ConfirmDialog
      title="Discard this entry?"
      action="Discard"
      look="danger"
      onClose={close}
      onConfirm={() => {
        onDiscard();
        close();
      }}
    >
      <bdi>{what}</bdi> was not saved. If you discard it, you have to type it again.
    </ConfirmDialog>
  );
}

function Item({ children, what, onContinue, onDiscard }: {
  children: ReactNode; what: string; onContinue: () => void; onDiscard: () => void;
}) {
  const dialogs = useDialogs();
  return (
    <li className="flex items-center gap-2 px-3 py-1">
      <p className="mr-auto min-w-0">{children}</p>
      <Button size="small" onClick={onContinue}>
        Continue
      </Button>
      <Button
        size="small"
        onClick={() => {
          dialogs.open(<DiscardDialog what={what} onDiscard={onDiscard} />);
        }}
      >
        Discard
      </Button>
    </li>
  );
}

/** The accounts for which there is such a list. */
export function useUnsavedAccounts(): ReadonlySet<number> {
  const { data: drafts = [] } = useQuery(draftsQuery);
  const failed = useFailed().map(({ typed }) => typed.accountId);
  return new Set([...failed, ...forgottenDrafts(drafts).map(({ account_id }) => account_id)]);
}

/**
 * Entries of an account, or of all of them, that were typed but not saved: because saving them failed after the user had already begun
 * with the next one, or because the browser was closed in the middle.
 */
export function UnsavedEntries({ accountId, onContinue, onDiscarded }: {
  accountId: number | null;
  onDiscarded: () => void;
  /** Calling `take` removes the entry from this list and returns it. Otherwise, it stays. */
  onContinue: (take: () => EntryState, isNew: boolean) => void;
}) {
  const client = useQueryClient();
  const isMeant = (id: number) => accountId === null || id === accountId;
  const failed = useFailed().filter(({ typed }) => isMeant(typed.accountId));
  const { data: drafts } = useSuspenseQuery(draftsQuery);
  const forgotten = forgottenDrafts(drafts).filter(({ account_id }) => isMeant(account_id));
  const discard = (id: string) => {
    adoptDraft(client, id);
    void discardDraft(client, id);
    onDiscarded();
  };
  const list = (
    <ul className="mt-2 max-h-40 divide-y divide-slate-200 overflow-y-auto rounded-md border border-red-300 bg-red-50 text-sm">
      {failed.map(({ typed, problem, forget }) => {
        const what = describe(typed.entry);
        return (
          <Item
            key={typed.id}
            what={what}
            onContinue={() => {
              onContinue(() => {
                forget();
                return refused(beginWith(typed), problem);
              }, true);
            }}
            onDiscard={() => {
              forget();
              discard(typed.id);
            }}
          >
            <strong>Not saved:</strong> <bdi>{what}</bdi>. {sentence(problem)}
          </Item>
        );
      })}
      {forgotten.map((draft) => {
        const { id, account_id, transaction_id, version, content } = draft;
        const typed: Typed = {
          id, accountId: account_id, entry: content,
          target: transaction_id === null || version === null ? null : { transactionId: transaction_id, version },
        };
        const what = describe(content);
        return (
          <Item
            key={id}
            what={what}
            onContinue={() => {
              onContinue(() => {
                adoptDraft(client, id);
                return beginWith(typed);
              }, typed.target === null);
            }}
            onDiscard={() => {
              discard(id);
            }}
          >
            <strong>{typed.target ? "A change that was not saved:" : "An entry that was not saved:"}</strong>{" "}
            <bdi>{what}</bdi>
          </Item>
        );
      })}
    </ul>
  );
  const [count, what] = failed.length === 1 ? ["An", "entry"] : [failed.length, "entries"];
  return (
    <>
      {/* Always there, because a screen reader tells only what is added to something that it already knows. It has no
          buttons, because it is not hidden behind a question. */}
      <p aria-live="polite" className="sr-only">
        {failed.length > 0 && `${count} ${what} could not be saved. The list is below the entries.`}
      </p>
      {failed.length + forgotten.length > 0 && list}
    </>
  );
}
