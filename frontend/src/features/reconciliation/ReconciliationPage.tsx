import { useSuspenseQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { Account, AccountState } from "../../api/client";
import { accountsQuery, accountTypesQuery, reconciliationsQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { Money } from "../../components/Money";
import { Page } from "../../components/Page";
import { sortedByText, SortHead, useOrder } from "../../components/SortHead";
import { BODY_ROW, CELL, HEAD, HEAD_AMOUNT, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay } from "../../lib/dates";
import { byName } from "../../lib/sort";
import { HowTo, State, useNewStatement } from "./parts";

type Column = "name" | "type";

function StateRow({ account, type, state }: { account: Account; type: string; state: AccountState }) {
  const { last, in_progress, needs_review, open_entries } = state;
  const navigate = useNavigate();
  const begin = useNewStatement();
  return (
    <tr className={BODY_ROW}>
      <td className={CELL}>
        <Link to={`/reconciliation/${account.id}`} className="text-accent hover:underline">
          <bdi>{account.name}</bdi>
        </Link>
      </td>
      <td className={cn(CELL, "max-md:hidden")}>
        <bdi>{type}</bdi>
      </td>
      <td className={cn(CELL, "tabular-nums")}>
        {last ? formatDay(last.statement_end) : <span className="text-slate-500">never</span>}
      </td>
      <td className={cn(CELL, NUMBER)}>{last && <Money amount={last.closing_balance} currency={account.currency_code} />}</td>
      <td className={cn(CELL, NUMBER)}>{open_entries.toLocaleString("en")}</td>
      <td className={CELL}>
        {needs_review > 0 ? (
          <State statement={{ status: "needs_review", difference: "0.00" }} />
        ) : in_progress !== null ? (
          <State statement={{ status: "in_progress", difference: "0.00" }} />
        ) : (
          last && <State statement={last} />
        )}
      </td>
      <td className="px-2 py-0.5 text-right">
        <Button
          size="small"
          aria-label={in_progress === null ? `New statement for ${account.name}` : `Continue with ${account.name}`}
          onClick={() => {
            if (in_progress === null) begin(account);
            else void navigate(`/reconciliation/${account.id}/${in_progress}`);
          }}
        >
          {in_progress === null ? "New statement" : "Continue"}
        </Button>
      </td>
    </tr>
  );
}

/** Every account that a bank can confirm, and up to which day that was done. */
export function ReconciliationPage() {
  const { data: states } = useSuspenseQuery(reconciliationsQuery);
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const { data: types } = useSuspenseQuery(accountTypesQuery);
  const { order, sortBy } = useOrder<Column>();
  const lines = states
    .flatMap((state) => {
      const account = accounts.find(({ id }) => id === state.account_id);
      const isUsed = account !== undefined && (!account.is_archived || state.in_progress !== null || state.needs_review > 0);
      return isUsed ? [{ state, account, name: account.name, type: types.find(({ id }) => id === account.account_type_id)?.name ?? "" }] : [];
    })
    .sort(byName);
  return (
    <Page title="Reconciliation" help="reconciliation">
      <p className="mb-3 max-w-3xl text-slate-600">
        Compare an account with a statement of your bank or card. You tick every entry that is on the statement, until
        the ticked entries lead to its closing balance.
      </p>
      <HowTo isOpen={states.every(({ last }) => last === null)} />
      {lines.length === 0 ? (
        <p className="text-slate-600">There is no account yet that has statements.</p>
      ) : (
        <table className={TABLE}>
          <thead>
            <tr>
              <SortHead column="name" order={order} onSort={sortBy}>
                Account
              </SortHead>
              <SortHead column="type" order={order} onSort={sortBy} className="w-[17%] max-md:hidden">
                Account type
              </SortHead>
              <th className={cn(HEAD, "w-32")}>Reconciled to</th>
              <th className={HEAD_AMOUNT}>Closing balance</th>
              <th className={cn(HEAD, "w-28 text-right")}>Open entries</th>
              <th className={cn(HEAD, "w-56")}>State</th>
              <th className={cn(HEAD, "w-36")}>
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {sortedByText(lines, order, (line, column) => line[column]).map((line) => (
              <StateRow key={line.account.id} {...line} />
            ))}
          </tbody>
        </table>
      )}
    </Page>
  );
}
