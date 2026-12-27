import { useSuspenseQuery } from "@tanstack/react-query";
import { Suspense } from "react";
import { Link } from "react-router";
import type { LinesWanted } from "../../api/client";
import { accountsQuery, entryLinesQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { Dialog, DialogBody, DialogButtons } from "../../components/Dialog";
import { useClose, useDialogs } from "../../components/dialogs";
import { Money } from "../../components/Money";
import { BODY_ROW, CELL, HEAD, HEAD_AMOUNT, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay } from "../../lib/dates";

function Lines({ wanted }: { wanted: LinesWanted }) {
  const { data: { currency, count, total, missing, lines } } = useSuspenseQuery(entryLinesQuery(wanted));
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const close = useClose();
  if (count === 0) return <p className="text-slate-600">There are no entries.</p>;
  return (
    <>
      {lines.length < count && (
        <p className="mb-2 text-slate-600">
          The total is that of all {count} entries. Only the latest {lines.length} are listed.
        </p>
      )}
      {missing > 0 && (
        <p className="mb-2 text-amber-800">
          {missing} of them {missing === 1 ? "has" : "have"} no exchange rate, so {missing === 1 ? "it is" : "they are"} not in the total.
        </p>
      )}
      <table className={TABLE}>
        <thead>
          <tr>
            <th className={cn(HEAD, "w-28")}>Date</th>
            <th className={HEAD}>Payee and comment</th>
            <th className={HEAD}>What it was</th>
            <th className={cn(HEAD, "w-36")}>Account</th>
            <th className={HEAD_AMOUNT}>Amount</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((line, index) => (
            <tr key={index} className={BODY_ROW}>
              <td className={cn(CELL, "tabular-nums")}>{formatDay(line.date)}</td>
              <td className={cn(CELL, "break-words")}>
                {line.payee !== null && <bdi className="mr-2">{line.payee}</bdi>}
                {line.comment !== null && <bdi className="text-slate-500">{line.comment}</bdi>}
              </td>
              <td className={CELL}>
                <bdi>{line.side}</bdi>
              </td>
              <td className={cn(CELL, "truncate")}>
                {line.account_id !== null && (
                  <Link
                    to={`/accounts/${line.account_id}`}
                    state={{ transactionId: line.transaction_id }}
                    className="text-accent hover:underline"
                    onClick={close}
                  >
                    <bdi>{accounts.find(({ id }) => id === line.account_id)?.name}</bdi>
                  </Link>
                )}
              </td>
              <td className={cn(CELL, NUMBER)}>
                {line.value === null ? <span className="text-amber-800">no rate</span> : <Money amount={line.value} currency={currency} />}
                {line.currency_code !== currency && (
                  <span className="block text-slate-500">
                    <Money amount={line.amount} currency={line.currency_code} />
                  </span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="border-t border-slate-300 font-semibold">
            <td className={CELL} colSpan={4}>Total</td>
            <td className={cn(CELL, NUMBER)}>
              <Money amount={total} currency={currency} />
            </td>
          </tr>
        </tfoot>
      </table>
    </>
  );
}

/** The entries behind a number. Their sum is this number. */
export function LinesDialog({ title, wanted }: { title: string; wanted: LinesWanted }) {
  const close = useClose();
  return (
    <Dialog title={title} onClose={close} className="w-220">
      <DialogBody>
        <Suspense fallback={<p>Opening ...</p>}>
          <Lines wanted={wanted} />
        </Suspense>
      </DialogBody>
      <DialogButtons>
        <Button autoFocus onClick={close}>Close</Button>
      </DialogButtons>
    </Dialog>
  );
}

/** An amount that opens the entries it consists of. */
export function Sum({ amount, currency, title, wanted, className }: {
  amount: string; currency: string; title: string; wanted: LinesWanted; className?: string;
}) {
  const dialogs = useDialogs();
  return (
    <button
      type="button"
      className={cn("rounded hover:underline", className)}
      title="Show the entries"
      aria-label={`${title}: show the entries`}
      onClick={() => {
        dialogs.open(<LinesDialog title={title} wanted={wanted} />);
      }}
    >
      <Money amount={amount} currency={currency} />
    </button>
  );
}
