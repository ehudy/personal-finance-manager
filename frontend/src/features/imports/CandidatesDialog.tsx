import { useQuery } from "@tanstack/react-query";
import type { EntryOnStatement, ImportRow } from "../../api/client";
import { candidatesQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { Dialog, DialogBody, DialogButtons } from "../../components/Dialog";
import { useClose } from "../../components/dialogs";
import { ProblemBox } from "../../components/ProblemBox";
import { formatDay } from "../../lib/dates";
import { formatMoney } from "../../lib/money";
import { EntryText } from "./parts";

/** All entries that could belong to a row, because they have its amount. The user chooses one. */
export function CandidatesDialog({ importId, row, currency, onChoose }: {
  importId: number; row: ImportRow; currency: string; onChoose: (entry: EntryOnStatement) => void;
}) {
  const close = useClose();
  const { data: entries, error } = useQuery(candidatesQuery(importId, row.id));
  return (
    <Dialog title="Which entry is it?" onClose={close} className="w-150">
      <DialogBody>
        <p className="mb-3">
          The bank says: {row.date && formatDay(row.date)}, <bdi>{row.description}</bdi>,{" "}
          <strong className="font-semibold">{row.amount && formatMoney(row.amount, currency)}</strong>
        </p>
        {error && <ProblemBox problem={error} />}
        {entries?.length === 0 && (
          <p className="text-slate-600">
            No free entry has this amount. If you find the entry in the register with another amount, correct it there
            first.
          </p>
        )}
        {entries && entries.length > 0 && (
          <ul className="divide-y divide-slate-100 border-y border-slate-200" aria-label="Entries with this amount">
            {entries.map((entry) => (
              <li key={entry.posting_id} className="flex items-center justify-between gap-3 py-1">
                <span className="min-w-0">
                  <EntryText entry={entry} />
                  {entry.is_reconciled && <span className="text-slate-500"> (reconciled)</span>}
                </span>
                <Button
                  size="small"
                  onClick={() => {
                    close();
                    onChoose(entry);
                  }}
                >
                  This one
                </Button>
              </li>
            ))}
          </ul>
        )}
      </DialogBody>
      <DialogButtons>
        <Button autoFocus onClick={close}>Close</Button>
      </DialogButtons>
    </Dialog>
  );
}
