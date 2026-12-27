import { FlaskConical } from "lucide-react";
import { resetDemo } from "../api/client";
import { useChange } from "../api/queries";
import { Button } from "../components/Button";
import { ConfirmDialog } from "../components/Dialog";
import { useCloseUnless, useDialogs } from "../components/dialogs";

function ResetDialog() {
  const change = useChange(resetDemo);
  const close = useCloseUnless(change.isRunning);
  return (
    <ConfirmDialog
      title="Bring back the original demo data?"
      action="Reset the demo"
      look="danger"
      problem={change.error}
      isBusy={change.isPending}
      onClose={close}
      onConfirm={() => {
        change.start(undefined);
      }}
    >
      <p>Everything that you have entered or changed in the demo is lost. Your real data is not concerned.</p>
      <p className="mt-2">This takes up to half a minute.</p>
    </ConfirmDialog>
  );
}

/** Above every page of the demo, so that nobody takes its data for real, or types real data into it. */
export function DemoBanner() {
  const { open } = useDialogs();
  return (
    <div className="flex flex-wrap items-center justify-center gap-x-4 gap-y-1 bg-violet-700 px-4 py-1 text-white">
      <p className="flex items-center gap-2">
        <FlaskConical aria-hidden="true" className="size-4 shrink-0" />
        <span>
          <strong className="font-semibold">Demo mode.</strong> All names and amounts are invented. Your real data is not
          here, and stays as it is.
        </span>
      </p>
      <Button
        size="small"
        onClick={() => {
          open(<ResetDialog />);
        }}
      >
        Reset the demo ...
      </Button>
    </div>
  );
}
