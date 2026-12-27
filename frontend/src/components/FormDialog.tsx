import { type ReactNode, useEffect, useRef, useState } from "react";
import { Button } from "./Button";
import { ConfirmDialog, Dialog, DialogBody, DialogButtons, DialogProblem } from "./Dialog";
import { useClose } from "./dialogs";
import { useGuard } from "./leaving";
import type { Form } from "./useForm";

interface FormDialogProps {
  title: string;
  submitLabel?: string;
  form: Form;
  /** Called when the window is closed without saving. */
  onDiscard?: () => void;
  /** Where the user guide explains this window. */
  help?: string;
  children: ReactNode;
  className?: string;
}

/** A form in a dialog. Enter saves, Esc closes, and nothing that was typed is lost without a question. */
export function FormDialog({ title, submitLabel = "Save", form, onDiscard, help, children, className }: FormDialogProps) {
  const element = useRef<HTMLFormElement>(null);
  const [isAsking, setIsAsking] = useState(false);
  // While it is being saved, the form stays, because the answer belongs to it. The question comes after a refusal.
  const { isLeaving, stay, leave } = useGuard(() => form.isChanged || form.isSaving);
  const closeDialog = useClose();
  const close = () => {
    onDiscard?.();
    closeDialog();
  };
  const tryToClose = () => {
    if (form.isSaving) return;
    if (form.isChanged) setIsAsking(true);
    else close();
  };

  useEffect(() => {
    element.current?.querySelector<HTMLElement>("[aria-invalid='true']")?.focus();
  }, [form.refusals]);

  return (
    <Dialog title={title} onClose={tryToClose} help={help} className={className}>
      <form
        ref={element}
        noValidate
        className="flex min-h-0 flex-col"
        onSubmit={(event) => {
          event.preventDefault();
          if (!form.isSaving) form.submit();
        }}
      >
        <DialogBody>
          <div className="space-y-3">{children}</div>
        </DialogBody>
        <DialogProblem problem={form.problem} />
        <DialogButtons>
          <Button onClick={tryToClose}>Cancel</Button>
          <Button type="submit" look="primary" isBusy={form.isSaving}>
            {submitLabel}
          </Button>
        </DialogButtons>
      </form>
      {(isAsking || isLeaving) && !form.isSaving && (
        <ConfirmDialog
          title="Discard the changes?"
          action="Discard"
          look="danger"
          cancel="Keep editing"
          onClose={() => {
            setIsAsking(false);
            stay();
          }}
          onConfirm={() => {
            if (isLeaving) leave();
            close();
          }}
        >
          What you typed in this window has not been saved.
        </ConfirmDialog>
      )}
    </Dialog>
  );
}
