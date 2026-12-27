import { useSuspenseQuery } from "@tanstack/react-query";
import { Suspense } from "react";
import { Link } from "react-router";
import { changeOccurrence, type Occurrence, type Schedule } from "../../api/client";
import { historyQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { Dialog, DialogBody, DialogButtons } from "../../components/Dialog";
import { useClose } from "../../components/dialogs";
import { AmountField, DateField, TextField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { Money } from "../../components/Money";
import { notify } from "../../components/Notices";
import { BODY_ROW, CELL, HEAD, HEAD_AMOUNT, NUMBER, TABLE } from "../../components/table";
import { type Errors, useForm } from "../../components/useForm";
import { cn } from "../../lib/cn";
import { formatDay, readDay } from "../../lib/dates";
import { formatMoney, isNegative, negate, readMoney } from "../../lib/money";

/** Changes only this one date. All others stay as they are. */
export function OccurrenceDialog({ schedule, occurrence }: { schedule: Schedule; occurrence: Occurrence }) {
  const close = useClose();
  const currency = schedule.currency_code;
  const isOutgoing = isNegative(schedule.amount);
  const hasOneAmount = schedule.lines.length === 1 && schedule.lines[0]?.other_amount === null;
  const form = useForm({
    initial: {
      date: formatDay(occurrence.date),
      amount: formatMoney(isOutgoing ? negate(occurrence.amount) : occurrence.amount),
      comment: occurrence.comment ?? "",
    },
    read: ({ date, amount, comment }) => {
      const [day, money] = [readDay(date), readMoney(amount, currency)];
      const errors: Errors = {
        ...(day === null && { date: "Enter a date." }),
        ...("problem" in money && { amount: money.problem }),
      };
      if (day === null || "problem" in money) return { errors };
      return { fields: { date: day, amount: isOutgoing ? negate(money.amount) : money.amount, comment } };
    },
    send: (fields) => changeOccurrence(occurrence, fields),
    onSaved: () => {
      close();
      notify("Only this date was changed.");
    },
  });
  return (
    <FormDialog title={`Change the date ${formatDay(occurrence.due_date)}`} form={form}>
      <DateField label="Date" {...form.text("date")} />
      {hasOneAmount ? (
        <AmountField label={`Amount in ${currency}`} currency={currency} {...form.text("amount")} />
      ) : (
        <p className="text-sm text-slate-600">
          This transaction has several amounts. To change them for this date, choose &quot;Enter with changes ...&quot; in its menu.
        </p>
      )}
      <TextField label="Comment" {...form.text("comment")} />
    </FormDialog>
  );
}

const DONE: Readonly<Record<string, string>> = { entered: "Entered", skipped: "Skipped" };

function History({ schedule }: { schedule: Schedule }) {
  const { data: done } = useSuspenseQuery(historyQuery(schedule.id));
  if (done.length === 0) return <p className="text-slate-600">No date has passed yet.</p>;
  return (
    <table className={TABLE}>
      <thead>
        <tr>
          <th className={cn(HEAD, "w-28")}>Date</th>
          <th className={HEAD}>What happened</th>
          <th className={HEAD_AMOUNT}>Amount</th>
        </tr>
      </thead>
      <tbody>
        {done.map((one) => (
          <tr key={one.key} className={BODY_ROW}>
            <td className={cn(CELL, "tabular-nums")}>{formatDay(one.date)}</td>
            <td className={CELL}>
              {one.is_deleted ? (
                "Entered, and deleted later"
              ) : one.transaction_id !== null ? (
                <Link
                  to={`/accounts/${schedule.account_id}`}
                  state={{ transactionId: one.transaction_id }}
                  className="text-accent hover:underline"
                >
                  Entered
                </Link>
              ) : (
                DONE[one.state]
              )}
            </td>
            <td className={cn(CELL, NUMBER)}>
              {one.state === "entered" && !one.is_deleted && <Money amount={one.amount} currency={schedule.currency_code} />}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function HistoryDialog({ schedule, name }: { schedule: Schedule; name: string }) {
  const close = useClose();
  return (
    <Dialog title={`History of ${name}`} onClose={close} className="w-140">
      <DialogBody>
        <Suspense fallback={<p>Opening ...</p>}>
          <History schedule={schedule} />
        </Suspense>
      </DialogBody>
      <DialogButtons>
        <Button autoFocus onClick={close}>Close</Button>
      </DialogButtons>
    </Dialog>
  );
}
