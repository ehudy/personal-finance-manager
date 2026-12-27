import { X } from "lucide-react";
import { Dialog as Radix } from "radix-ui";
import { type KeyboardEvent, type ReactNode, useState } from "react";
import { cn } from "../lib/cn";
import { Button, IconButton } from "./Button";
import { DialogHost } from "./dialogs";
import { rememberFocus } from "./focus";
import { HelpButton } from "./help/HelpButton";
import { ProblemBox } from "./ProblemBox";

interface DialogProps {
  title: string;
  /** Called for Esc and the button in the corner. A click beside the dialog does nothing, so nothing is lost. */
  onClose: () => void;
  /** Where the user guide explains this window. */
  help?: string | undefined;
  children: ReactNode;
  className?: string | undefined;
}

/** Every dialog of the application. It is open as long as it is shown. */
export function Dialog({ title, onClose, help, children, className }: DialogProps) {
  const [returnFocus] = useState(rememberFocus);

  return (
    <Radix.Root
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <Radix.Portal>
        {/* The overlay of the library would add a style to the page, which the content policy forbids. */}
        <div className="fixed inset-0 z-40 bg-slate-900/40" />
      </Radix.Portal>
      <Radix.Portal>
        <Radix.Content
          aria-describedby={undefined}
          onInteractOutside={(event) => {
            event.preventDefault();
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            returnFocus();
          }}
          className={cn(
            "fixed top-[7vh] left-1/2 z-40 flex max-h-[86vh] w-120 max-w-[calc(100vw-2rem)] -translate-x-1/2 flex-col",
            "rounded-lg border border-slate-200 bg-white shadow-2xl outline-none",
            className,
          )}
        >
          <Radix.Title className="py-3.5 pr-20 pl-5 text-lg leading-6 font-semibold tracking-tight">{title}</Radix.Title>
          {children}
          {help !== undefined && (
            <div className="absolute top-2.5 right-11">
              <DialogHost><HelpButton place={help} about={title} /></DialogHost>
            </div>
          )}
          <Radix.Close asChild>
            <IconButton label="Close" className="absolute top-2.5 right-3">
              <X />
            </IconButton>
          </Radix.Close>
        </Radix.Content>
      </Radix.Portal>
    </Radix.Root>
  );
}

export function DialogBody({ children }: { children: ReactNode }) {
  return <div className="min-h-0 overflow-y-auto border-t border-slate-200 px-5 py-4">{children}</div>;
}

/** Between the content and the buttons. In a small window, a refusal above a long form would not be seen. */
export function DialogProblem({ problem }: { problem: Error | null }) {
  return (
    problem && (
      <div className="border-t border-slate-200 px-5 py-3">
        <ProblemBox problem={problem} />
      </div>
    )
  );
}

/** The left and right arrow keys go from one button to the next. In Safari, Tab leaves out buttons at first. */
export function DialogButtons({ children }: { children: ReactNode }) {
  function handleKey(event: KeyboardEvent<HTMLDivElement>) {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    const buttons = [...event.currentTarget.querySelectorAll<HTMLElement>("button:enabled")];
    const from = buttons.findIndex((button) => button === event.target);
    if (step === 0 || from === -1) return;
    event.preventDefault();
    buttons[(from + step + buttons.length) % buttons.length]?.focus();
  }

  return (
    <div
      className="flex justify-end gap-2 rounded-b-lg border-t border-slate-200 bg-slate-50 px-5 py-3"
      onKeyDown={handleKey}
    >
      {children}
    </div>
  );
}

interface ConfirmDialogProps {
  title: string;
  children: ReactNode;
  /** What happens, for example "Delete". Never just "OK". */
  action: string;
  look?: "primary" | "danger";
  cancel?: string;
  problem?: Error | null;
  isBusy?: boolean;
  onConfirm: () => void;
  onClose: () => void;
}

/** Asks before something happens. The first button, which has the focus, changes nothing. */
export function ConfirmDialog({
  title, children, action, look = "primary", cancel = "Cancel", problem = null, isBusy = false, onConfirm, onClose,
}: ConfirmDialogProps) {
  return (
    <Dialog title={title} onClose={onClose}>
      <DialogBody>{problem ? <ProblemBox problem={problem} /> : children}</DialogBody>
      <DialogButtons>
        <Button onClick={onClose}>{problem ? "Close" : cancel}</Button>
        {!problem && (
          <Button look={look} isBusy={isBusy} onClick={onConfirm}>
            {action}
          </Button>
        )}
      </DialogButtons>
    </Dialog>
  );
}
