import { useQueryClient, useSuspenseQuery } from "@tanstack/react-query";
import { CircleCheck, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import type { Account, ChangedEntry, StatementDetails } from "../../api/client";
import { accountTypesQuery, statementsQuery } from "../../api/queries";
import { useDialogs } from "../../components/dialogs";
import { notify } from "../../components/Notices";
import { formatDay } from "../../lib/dates";
import { formatMoney, isZero } from "../../lib/money";
import { StatementDialog } from "./StatementDialog";

export const STATES: Readonly<Record<StatementDetails["status"], string>> = {
  in_progress: "In progress", completed: "Completed", needs_review: "Check again",
};

export const periodOf = ({ statement_start, statement_end }: Pick<StatementDetails, "statement_start" | "statement_end">) =>
  `${formatDay(statement_start)} to ${formatDay(statement_end)}`;

/** How it stands with a statement. The words say it too, never only the color. */
export function State({ statement: { status, difference } }: { statement: Pick<StatementDetails, "status" | "difference"> }) {
  if (status === "needs_review") {
    return (
      <span className="inline-flex items-center gap-1 font-medium text-amber-800">
        <TriangleAlert aria-hidden="true" className="size-4 shrink-0" />
        {STATES[status]}
      </span>
    );
  }
  if (status === "in_progress") return <span className="text-accent-dark">{STATES[status]}</span>;
  return (
    <span className="inline-flex items-center gap-1 text-emerald-800">
      <CircleCheck aria-hidden="true" className="size-4 shrink-0" />
      {isZero(difference) ? STATES[status] : "Completed with a difference"}
    </span>
  );
}

/** The way through a statement in a few lines. The help explains more. */
export function HowTo({ isOpen = false }: { isOpen?: boolean }) {
  return (
    <details open={isOpen} className="mb-3 max-w-4xl rounded-md border border-slate-200 px-3 py-1.5 text-sm">
      <summary className="w-fit cursor-pointer font-medium">How to reconcile an account</summary>
      <ol className="mt-1 list-decimal space-y-0.5 pl-5 text-slate-700">
        <li>
          Take the statement of the bank or card, and choose &quot;New statement&quot;. Type its closing date and closing
          balance. The previous reconciled balance is filled in, and should equal the opening balance of the statement.
        </li>
        <li>Tick every entry that is on the statement, with a click or the space bar. Do not tick what is not on it.</li>
        <li>Add what is missing with &quot;New entry&quot;, and correct entries with a wrong amount.</li>
        <li>When the remaining difference is 0.00, choose &quot;Complete&quot;. The ticked entries become reconciled.</li>
        <li>
          If a difference remains, choose &quot;Complete&quot; as well. You can then go on looking, record the difference with a
          reason, or let the application add an adjustment that you confirm.
        </li>
      </ol>
    </details>
  );
}

/** The entry that balances a statement, and why. It is in the register like every other one. */
export function AdjustmentNote({ statement: { account_id, adjustment }, currency }: {
  statement: Pick<StatementDetails, "account_id" | "adjustment">; currency: string;
}) {
  if (adjustment === null) return null;
  return (
    <>
      Contains a{" "}
      <Link
        to={`/accounts/${account_id}`}
        state={{ transactionId: adjustment.transaction_id }}
        className="text-accent hover:underline"
      >
        reconciliation adjustment
      </Link>{" "}
      of {formatMoney(adjustment.amount, currency)} on {formatDay(adjustment.date)}
      {adjustment.reason !== null && <>: <bdi>{adjustment.reason}</bdi></>}
    </>
  );
}

export function useIsDebt(): (account: Account) => boolean {
  const { data: types } = useSuspenseQuery(accountTypesQuery);
  return (account) => types.find(({ id }) => id === account.account_type_id)?.ledger_class === "liability";
}

/** Opens the window for the next statement of an account, and then the page on which its entries are ticked. */
export function useNewStatement(): (account: Account) => void {
  const client = useQueryClient();
  const dialogs = useDialogs();
  const navigate = useNavigate();
  const isDebt = useIsDebt();
  return (account) => {
    client.query(statementsQuery(account.id)).then(({ next, reconciled_balance }) => {
      dialogs.open(
        <StatementDialog
          account={account}
          known={next}
          reconciled={reconciled_balance}
          isDebt={isDebt(account)}
          onSaved={(id) => void navigate(`/reconciliation/${account.id}/${id}`)}
        />,
      );
    }, (problem: unknown) => {
      notify(problem as Error);
    });
  };
}

/** What has changed since the statements were completed. */
export function Changes({ changes, currency, children }: { changes: readonly ChangedEntry[]; currency: string; children?: ReactNode }) {
  if (changes.length === 0) return null;
  return (
    <div className="mb-3 max-w-4xl rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
      <p className="font-medium">Reconciled entries were changed afterwards</p>
      <ul className="max-h-40 list-disc overflow-y-auto pl-5">
        {changes.map(({ reconciliation_id, date, description, amount, now_amount, now_date }, index) => (
          <li key={`${reconciliation_id} ${index}`}>
            {formatDay(date)}
            {description && (
              <>
                , <bdi>{description}</bdi>
              </>
            )}
            , {formatMoney(amount, currency)}:{" "}
            {now_amount === null || now_date === null
              ? "no longer in this account"
              : `now ${[now_date !== date && formatDay(now_date), now_amount !== amount && formatMoney(now_amount, currency)].filter(Boolean).join(", ")}`}
          </li>
        ))}
      </ul>
      {children}
    </div>
  );
}
