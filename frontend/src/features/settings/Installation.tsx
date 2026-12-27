import { useMutation, useSuspenseQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { checkData, type CheckResult, stopApplication } from "../../api/client";
import { statusQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { Dialog, DialogBody, DialogButtons } from "../../components/Dialog";
import { useClose, useDialogs } from "../../components/dialogs";
import { ProblemBox } from "../../components/ProblemBox";
import { formatDate, formatDateTime, formatSize } from "../../lib/format";
import { StopAfter } from "./StopAfter";

const REASONS: Record<string, string> = {
  update: "before an update of the application",
  migration: "before a change of the database",
  currency: "before a change of the base currency",
  restore: "before a backup was restored",
  reset: "before all data was deleted",
};

function Result({ result }: { result: CheckResult }) {
  if (result.problems.length === 0) {
    return <p className="text-emerald-800">No problems were found on {formatDateTime(result.checked_at)}.</p>;
  }
  return (
    <div role="alert" className="mt-2 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-red-900">
      <p className="font-medium">Something in your data is not right.</p>
      <ul className="my-1 list-disc pl-5">
        {result.problems.map((problem) => (
          <li key={problem}>{problem}</li>
        ))}
      </ul>
      <p>
        Nothing was changed. Enter nothing more for now. Restore your latest backup on the page Backup / Restore, or
        go back to a safety copy as section 7 of docs/BACKUP_RESTORE.md in the folder of the application explains.
      </p>
    </div>
  );
}

/** Looks for damage and for violated accounting rules. The same check runs whenever the application starts. */
export function DataCheck() {
  const check = useMutation({ mutationFn: checkData });
  return (
    <div>
      <div className="flex flex-wrap items-center gap-3">
        <Button
          isBusy={check.isPending}
          onClick={() => {
            if (!check.isPending) check.mutate();
          }}
        >
          Check my data now
        </Button>
        {check.data?.problems.length === 0 && <Result result={check.data} />}
      </div>
      {check.data && check.data.problems.length > 0 && <Result result={check.data} />}
      {check.error && <ProblemBox problem={check.error} className="mt-2" />}
    </div>
  );
}

function Row({ name, children }: { name: string; children: ReactNode }) {
  return (
    <>
      <dt className="text-slate-500">{name}</dt>
      <dd className="min-w-0">{children}</dd>
    </>
  );
}

function Stopped() {
  const close = useClose();
  return (
    <Dialog title="The application was stopped" onClose={close}>
      <DialogBody>
        <p>Everything is saved. You can close this page now.</p>
        <p className="mt-2">To continue later, open the application again in the same way as before.</p>
      </DialogBody>
      <DialogButtons>
        <Button onClick={close}>Close</Button>
      </DialogButtons>
    </Dialog>
  );
}

function StopButton() {
  const { open } = useDialogs();
  const stop = useMutation({
    mutationFn: stopApplication,
    onSuccess: () => {
      open(<Stopped />);
    },
  });
  return (
    <>
      <Button
        isBusy={stop.isPending}
        onClick={() => {
          if (!stop.isPending) stop.mutate();
        }}
      >
        Stop the application
      </Button>
      {stop.error && <ProblemBox problem={stop.error} className="mt-2" />}
    </>
  );
}

export function Installation() {
  const { data: status } = useSuspenseQuery(statusQuery);
  const { database, last_safety_copy: copy } = status;
  return (
    <>
      <dl className="grid grid-cols-[max-content_1fr] gap-x-6 gap-y-1">
        <Row name="Running since">{formatDateTime(status.started_at)}</Row>
        <Row name="Database created">
          {formatDate(database.created_at)}, {formatSize(database.size_bytes)}, structure {database.revision}
        </Row>
        <Row name="Last safety copy">
          {copy
            ? `${formatDateTime(copy.created_at)}, ${REASONS[copy.reason] ?? copy.reason}`
            : "None yet. One is made before every update."}
        </Row>
        <Row name="Data folder">
          <bdi dir="ltr" className="select-all">
            {status.data_folder}
          </bdi>
        </Row>
        <Row name="Computer">
          {status.system}, SQLite {database.sqlite_version}
        </Row>
      </dl>
      <p className="mt-3 mb-2 text-slate-600">
        Closing this page does not stop the application at once. It goes on in the background, which needs very little,
        until nobody has used it for a while. You can also just shut down the computer.
      </p>
      <StopAfter />
      <div className="mt-3">
        <StopButton />
      </div>
    </>
  );
}
