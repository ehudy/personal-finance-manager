import type { ReactNode } from "react";
import { ApiProblem } from "../api/client";
import { useChange } from "../api/queries";
import { ConfirmChanges } from "./ConfirmChanges";
import { ConfirmDialog } from "./Dialog";
import { useClose, useCloseUnless } from "./dialogs";
import { notify } from "./Notices";

interface DeleteDialogProps {
  /** What it is, for example "account". */
  what: string;
  name: string;
  /** If "Delete the account?" or "The account was deleted." does not say what happens. */
  title?: string;
  notice?: string;
  /** It goes to the recycle bin, and can be restored. */
  isRecycled?: boolean;
  /** What else disappears. */
  children?: ReactNode;
  /** `confirmed` is the confirmation of a refusal that the user has seen. */
  send: (confirmed: string | null) => Promise<unknown>;
  onDeleted?: () => void;
}

/** Asks before deleting. If it is in use, the server refuses, and this dialog lists what uses it. */
export function DeleteDialog({
  what, name, title = `Delete the ${what}?`, isRecycled = false, children, send, onDeleted,
  notice = `The ${what} ${isRecycled ? "is now in the recycle bin" : "was deleted"}.`,
}: DeleteDialogProps) {
  const close = useClose();
  const change = useChange(send);
  const cancel = useCloseUnless(change.isRunning);
  const start = (confirmed: string | null) => {
    change.start(confirmed, {
      onSuccess: () => {
        close();
        onDeleted?.();
        notify(notice);
      },
    });
  };
  if (change.error instanceof ApiProblem && change.error.confirmation !== null) {
    const { confirmation } = change.error;
    return (
      <ConfirmChanges
        problem={change.error}
        action="Delete anyway"
        isBusy={change.isPending}
        onClose={cancel}
        onConfirm={() => {
          start(confirmation);
        }}
      />
    );
  }
  return (
    <ConfirmDialog
      title={change.error ? "Not deleted" : title}
      action="Delete"
      look="danger"
      problem={change.error}
      isBusy={change.isPending}
      onClose={cancel}
      onConfirm={() => {
        start(null);
      }}
    >
      <p>
        <bdi className="font-semibold">{name}</bdi>{" "}
        {isRecycled ? "goes to the recycle bin. You can restore it there." : "will be deleted. This cannot be undone."}
      </p>
      {children}
    </ConfirmDialog>
  );
}
