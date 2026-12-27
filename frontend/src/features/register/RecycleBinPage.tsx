import { ArchiveRestore, Trash2 } from "lucide-react";
import { useCallback, useState } from "react";
import { ApiProblem, emptyRecycleBin, eraseEntry, getRecycleBin, restoreEntry, type Row } from "../../api/client";
import { useChange } from "../../api/queries";
import { Button } from "../../components/Button";
import { ConfirmChanges } from "../../components/ConfirmChanges";
import { DeleteDialog } from "../../components/DeleteDialog";
import { useClose, useCloseUnless, useDialogs } from "../../components/dialogs";
import { notify } from "../../components/Notices";
import { Page } from "../../components/Page";
import { type Column, columnsOf, type Layout } from "./columns";
import { Count, EntryTable } from "./EntryTable";
import type { Source } from "./rows";
import { describeRow, Shown } from "./Shown";
import { useSides } from "./sides";
import { useList } from "./useList";
import { isFiltered } from "./view";

const COLUMNS = columnsOf(
  "deleted_at", "date", "account", "payee", "category", "comment", "outgoing", "incoming", "currency",
);
const DELETED: Source = {
  key: ["recycle-bin"], load: getRecycleBin, usual: { column: "deleted_at", descending: true },
};

/** An investment transaction whose return changes later ones. */
function RestoreDialog({ row, problem }: { row: Row; problem: ApiProblem }) {
  const close = useClose();
  const change = useChange((confirmed: string | null) => restoreEntry(row, confirmed));
  const cancel = useCloseUnless(change.isRunning);
  return (
    <ConfirmChanges
      problem={problem}
      action="Restore"
      isBusy={change.isPending}
      onClose={cancel}
      onConfirm={() => {
        change.start(problem.confirmation, {
          onSuccess: () => {
            close();
            notify("The entry was restored.");
          },
          onError: (other) => {
            close();
            notify(other);
          },
        });
      }}
    />
  );
}

/** Deleted entries. They can be restored, or deleted for good. */
export function RecycleBinPage() {
  const dialogs = useDialogs();
  const sides = useSides(null); // here, only the names are needed
  const [layout, onLayout] = useState<Layout | null>(null);
  const list = useList({ source: DELETED, all: COLUMNS, layout, onLayout });
  const { rows } = list;
  const restore = useChange((row: Row) => restoreEntry(row));
  const count = rows === null || isFiltered(rows.view) ? 0 : rows.count;
  const content = useCallback((row: Row, { id }: Column) => <Shown row={row} column={id} sides={sides} />, [sides]);

  return (
    <Page
      title="Recycle Bin"
      help="entering-transactions#changing-and-deleting"
      fillsWindow
      actions={
        <Button
          disabled={count === 0}
          onClick={() => {
            dialogs.open(
              <DeleteDialog
                what="recycle bin"
                title="Empty the recycle bin?"
                notice="The recycle bin is empty."
                name={count === 1 ? "The entry in the recycle bin" : `All ${count.toLocaleString("en")} entries in the recycle bin`}
                send={() => emptyRecycleBin(rows?.recycleBin ?? "")}
              />,
            );
          }}
        >
          <Trash2 aria-hidden="true" />
          Empty the recycle bin ...
        </Button>
      }
    >
      <EntryTable
        list={list}
        label="Deleted entries"
        nothing="The recycle bin is empty."
        content={content}
        onGo={list.goTo}
        menu={(row) => [
          {
            label: "Restore",
            icon: ArchiveRestore,
            onSelect: () => {
              const onSuccess = () => {
                notify("The entry was restored.");
              };
              const onError = (problem: Error) => {
                if (problem instanceof ApiProblem && problem.confirmation !== null) {
                  dialogs.open(<RestoreDialog row={row} problem={problem} />);
                } else notify(problem);
              };
              restore.start(row, { onSuccess, onError });
            },
          },
          {
            label: "Delete for good ...",
            icon: Trash2,
            danger: true,
            onSelect: () => {
              dialogs.open(
                <DeleteDialog
                  what="entry"
                  name={describeRow(row)}
                  send={() => eraseEntry(row)}
                  onDeleted={list.focus}
                />,
              );
            },
          },
        ]}
      >
        Deleted entries stay here until you delete them for good. They are not part of any balance.
      </EntryTable>
      <div className="mt-2 flex min-h-7 items-center text-sm">
        <Count list={list} />
      </div>
    </Page>
  );
}
