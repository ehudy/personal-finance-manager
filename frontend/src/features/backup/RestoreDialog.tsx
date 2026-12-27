import type { ReactNode } from "react";
import { type BackupPreview, cancelRestore, restoreBackup } from "../../api/client";
import { useChange } from "../../api/queries";
import { Button } from "../../components/Button";
import { Dialog, DialogBody, DialogButtons, DialogProblem } from "../../components/Dialog";
import { useCloseUnless } from "../../components/dialogs";
import { Money } from "../../components/Money";
import { BODY_ROW, CELL, HEAD, TABLE } from "../../components/table";
import { formatDay } from "../../lib/dates";
import { formatDateTime } from "../../lib/format";
import { KINDS, newEntries } from "./names";

type Contents = BackupPreview["backup"];

const LINES: readonly { name: string; show: (contents: Contents) => ReactNode }[] = [
  { name: "Accounts", show: ({ accounts }) => accounts },
  { name: "Entries", show: ({ entries }) => entries },
  { name: "Last entry", show: ({ last_date }) => (last_date === null ? "None" : formatDay(last_date)) },
  {
    name: "Net worth",
    show: ({ net_worth, base_currency, without_rate }) =>
      net_worth === null ? `Unknown, no rate for ${without_rate.join(", ")}` : <Money amount={net_worth} currency={base_currency} />,
  },
];

/** Shows the backup next to the current data, and replaces the data only after the user agreed. */
export function RestoreDialog({ preview }: { preview: BackupPreview }) {
  const restore = useChange(restoreBackup);
  const close = useCloseUnless(restore.isRunning);
  const cancel = () => {
    if (restore.isRunning()) return;
    void cancelRestore().catch(() => null); // it is also removed at the next start
    close();
  };
  return (
    <Dialog title="Replace your data by this backup?" onClose={cancel} className="w-160">
      <DialogBody>
        <p>
          {KINDS[preview.kind]} backup of {formatDateTime(preview.created_at)}, made with version {preview.app_version}.
          It was checked and is complete.
        </p>
        <bdi className="block break-all text-slate-500">{preview.file_name}</bdi>
        <table className={`${TABLE} mt-3`}>
          <thead>
            <tr>
              <th className={`${HEAD} w-28`}>
                <span className="sr-only">What</span>
              </th>
              <th className={HEAD}>In the backup</th>
              <th className={HEAD}>Your data now</th>
            </tr>
          </thead>
          <tbody>
            {LINES.map(({ name, show }) => (
              <tr key={name} className={BODY_ROW}>
                <th scope="row" className={`${CELL} text-left font-normal text-slate-500`}>
                  {name}
                </th>
                <td className={CELL}>{show(preview.backup)}</td>
                <td className={CELL}>{show(preview.current)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {preview.new_entries > 0 && (
          <p className="mt-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2">
            Your data now has {newEntries(preview.new_entries)} that {preview.new_entries === 1 ? "is" : "are"} in no
            backup yet. To keep a backup of {preview.new_entries === 1 ? "it" : "them"}, cancel and back up first.
          </p>
        )}
        <p className="mt-3">
          Everything you have now is replaced, including categories and settings. A safety copy of it is kept on this
          computer.
        </p>
      </DialogBody>
      <DialogProblem problem={restore.error} />
      <DialogButtons>
        <Button onClick={cancel}>Cancel</Button>
        <Button
          look="danger"
          isBusy={restore.isPending}
          onClick={() => {
            restore.start(preview.id);
          }}
        >
          {restore.isPending ? "Replacing ..." : "Replace my data"}
        </Button>
      </DialogButtons>
    </Dialog>
  );
}
