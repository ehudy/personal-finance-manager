import { useSuspenseQuery } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { type Account, deleteEntry, type Valuation } from "../../api/client";
import { valuationsQuery } from "../../api/queries";
import { Button, IconButton } from "../../components/Button";
import { DeleteDialog } from "../../components/DeleteDialog";
import { Dialog, DialogBody, DialogButtons } from "../../components/Dialog";
import { useClose, useDialogs } from "../../components/dialogs";
import { Money } from "../../components/Money";
import { BODY_ROW, CELL, HEAD, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay } from "../../lib/dates";
import { formatMoney } from "../../lib/money";
import { ValueDialog } from "./ValueDialog";

const REASONS = { none: "no value was stated yet", old: "the last value is old, so this is an estimate" } as const;

/** All stated values of an account, and the periods for which there is no reliable one. */
export function ValuesDialog({ account }: { account: Account }) {
  const close = useClose();
  const dialogs = useDialogs();
  const { data: { valuations, unreliable } } = useSuspenseQuery(valuationsQuery(account.id));
  const state = (one?: Valuation) => {
    dialogs.open(<ValueDialog account={account} {...(one && { stated: { ...one, transactionId: one.transaction_id } })} />);
  };
  return (
    <Dialog title={`Stated values of ${account.name}`} onClose={close} className="w-192">
      <DialogBody>
        {valuations.length === 0 ? (
          <p className="text-slate-600">There are no stated values yet. Type one from a statement whenever you have it.</p>
        ) : (
          <table className={TABLE}>
            <thead>
              <tr>
                <th className={cn(HEAD, "w-28")}>Date</th>
                <th className={cn(HEAD, "w-30 text-right")}>Value</th>
                <th className={cn(HEAD, "w-32 text-right")}>Paid in or out</th>
                <th className={cn(HEAD, "w-28 text-right")}>Growth</th>
                <th className={HEAD}>Comment</th>
                <th className={cn(HEAD, "w-20")}>
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {valuations.map((one) => (
                <tr key={one.transaction_id} className={BODY_ROW}>
                  <td className={CELL}>{formatDay(one.date)}</td>
                  <td className={cn(CELL, NUMBER, "font-medium")}>
                    <Money amount={one.value} />
                  </td>
                  <td className={cn(CELL, NUMBER)}>
                    <Money amount={one.paid_in} />
                  </td>
                  <td className={cn(CELL, NUMBER)}>
                    <Money amount={one.growth} />
                  </td>
                  <td className={cn(CELL, "truncate")}>
                    <bdi title={one.comment ?? undefined}>{one.comment}</bdi>
                  </td>
                  <td className={cn(CELL, "py-0 text-right whitespace-nowrap")}>
                    <IconButton label={`Change the value of ${formatDay(one.date)}`} onClick={() => { state(one); }}>
                      <Pencil />
                    </IconButton>
                    <IconButton
                      label={`Delete the value of ${formatDay(one.date)}`}
                      onClick={() => {
                        dialogs.open(
                          <DeleteDialog
                            what="entry"
                            name={`The value of ${formatDay(one.date)}, ${formatMoney(one.value, account.currency_code)}`}
                            isRecycled
                            send={() => deleteEntry(one)}
                          />,
                        );
                      }}
                    >
                      <Trash2 />
                    </IconButton>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {unreliable.length > 0 && (
          <section className="mt-4">
            <h3 className="font-semibold">Without a reliable value</h3>
            <ul className="mt-1 list-disc pl-5 text-sm text-slate-700">
              {unreliable.map(({ state: reason, date_from, date_to }) => (
                <li key={date_from}>
                  {date_from === date_to ? formatDay(date_from) : `${formatDay(date_from)} to ${formatDay(date_to)}`}: {REASONS[reason]}
                </li>
              ))}
            </ul>
          </section>
        )}
        <p className="mt-3 text-sm text-slate-600">
          The first value also contains the opening balance under &quot;Paid in or out&quot;. Growth is not income.
        </p>
      </DialogBody>
      <DialogButtons>
        <Button onClick={close}>Close</Button>
        {/* Not the first pencil above: Esc would only close its tooltip, and not the window. */}
        <Button look="primary" autoFocus onClick={() => { state(); }}>
          <Plus aria-hidden="true" />
          State the value ...
        </Button>
      </DialogButtons>
    </Dialog>
  );
}
