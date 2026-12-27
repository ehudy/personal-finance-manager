import { useSuspenseQuery } from "@tanstack/react-query";
import { useState } from "react";
import { resetAll } from "../../api/client";
import { statusQuery, useChange } from "../../api/queries";
import { Button } from "../../components/Button";
import { Dialog, DialogBody, DialogButtons, DialogProblem } from "../../components/Dialog";
import { useCloseUnless, useDialogs } from "../../components/dialogs";
import { TextField } from "../../components/fields";

const WORD = "RESET";
const DELETED = [
  "all accounts with their transactions, transfers and reconciliations",
  "securities, prices, purchases, sales and stated values",
  "categories, payees, budgets and recurring transactions",
  "exchange rates, imports, unsaved entries and the recycle bin",
  "your own account types and all settings, such as the base currency",
];

function ResetDialog() {
  const reset = useChange(resetAll);
  const close = useCloseUnless(reset.isRunning);
  const [typed, setTyped] = useState("");
  const [error, setError] = useState<string>();
  return (
    <Dialog title="Delete all data and begin again?" onClose={close} help="settings-and-your-data#beginning-again">
      <form
        noValidate
        className="flex min-h-0 flex-col"
        onSubmit={(event) => {
          event.preventDefault();
          if (typed.trim() !== WORD) setError(`Type ${WORD} in capital letters.`);
          else reset.start(WORD);
        }}
      >
        <DialogBody>
          <p>This deletes everything that this application contains:</p>
          <ul className="my-1 list-disc pl-5">
            {DELETED.map((one) => (
              <li key={one}>{one}</li>
            ))}
          </ul>
          <p className="mt-2">
            Afterwards the application is as after its installation, with the predefined account types. Files with backups
            stay where they are, and the demo is not concerned.
          </p>
          <p className="mt-2 mb-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2">
            Before anything is deleted, a complete backup is made and checked. If that fails, nothing is deleted. You can
            restore it on the page Backup / Restore.
          </p>
          <TextField
            label={`Type ${WORD} to confirm`}
            value={typed}
            error={error}
            autoFocus
            onChange={(text) => {
              setTyped(text);
              setError(undefined);
            }}
          />
        </DialogBody>
        <DialogProblem problem={reset.error} />
        <DialogButtons>
          <Button onClick={close}>Cancel</Button>
          <Button type="submit" look="danger" isBusy={reset.isPending}>
            {reset.isPending ? "Backing up and deleting ..." : "Delete all data"}
          </Button>
        </DialogButtons>
      </form>
    </Dialog>
  );
}

/** What cannot be taken back with a click. It is the last thing on the page, and looks different. */
export function DangerZone() {
  const { data: { environment } } = useSuspenseQuery(statusQuery);
  const { open } = useDialogs();
  return (
    <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3 rounded-md border border-red-300 bg-red-50/50 px-4 py-3">
      <div className="max-w-xl">
        <h3 className="font-medium text-red-900">Reset all application data</h3>
        {environment === "demo" ? (
          <p>The demo has a button of its own for this, at the top of every page. It brings back the original demo data.</p>
        ) : (
          <p>
            Deletes all accounts, transactions, lists and settings, and begins again with an empty application. This is
            useful after trying it out, or to repeat an import from Quicken. A backup is made first.
          </p>
        )}
      </div>
      {environment !== "demo" && (
        <Button
          look="danger"
          onClick={() => {
            open(<ResetDialog />);
          }}
        >
          Reset all data ...
        </Button>
      )}
    </div>
  );
}
