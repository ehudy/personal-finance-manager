import { useSuspenseQuery } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router";
import { type Account, deleteStatement, type StatementDetails } from "../../api/client";
import { accountsQuery, reconciliationsQuery, statementsQuery } from "../../api/queries";
import { MissingPage } from "../../app/problems";
import { Button } from "../../components/Button";
import { DeleteDialog } from "../../components/DeleteDialog";
import { useDialogs } from "../../components/dialogs";
import { Menu } from "../../components/Menu";
import { Money } from "../../components/Money";
import { Page } from "../../components/Page";
import { BODY_ROW, CELL, CELL_MENU, HEAD, HEAD_AMOUNT, HEAD_MENU, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { isZero } from "../../lib/money";
import { AdjustmentNote, Changes, HowTo, periodOf, State, useNewStatement } from "./parts";

function StatementRow({ statement, currency }: { statement: StatementDetails; currency: string }) {
  const { id, account_id, opening_balance, closing_balance, entries, difference, note, status } = statement;
  const dialogs = useDialogs();
  return (
    <tr className={BODY_ROW}>
      <td className={CELL}>
        <Link to={`/reconciliation/${account_id}/${id}`} className="text-accent tabular-nums hover:underline">
          {periodOf(statement)}
        </Link>
      </td>
      <td className={cn(CELL, NUMBER)}>
        <Money amount={opening_balance} />
      </td>
      <td className={cn(CELL, NUMBER)}>
        <Money amount={closing_balance} />
      </td>
      <td className={cn(CELL, NUMBER)}>{entries.toLocaleString("en")}</td>
      <td className={cn(CELL, NUMBER)}>{isZero(difference) ? "" : <Money amount={difference} />}</td>
      <td className={CELL}>
        <State statement={statement} />
        {note !== null && (
          <p className="text-slate-600">
            <bdi>{note}</bdi>
          </p>
        )}
        {statement.adjustment !== null && (
          <p className="text-slate-600">
            <AdjustmentNote statement={statement} currency={currency} />
          </p>
        )}
      </td>
      <td className={CELL_MENU}>
        {status === "in_progress" && (
          <Menu
            label="Actions for the statement in progress"
            items={[
              {
                label: "Delete ...",
                icon: Trash2,
                danger: true,
                onSelect: () => {
                  dialogs.open(<DeleteStatementDialog statement={statement} />);
                },
              },
            ]}
          />
        )}
      </td>
    </tr>
  );
}

/** Only for one that is not completed. */
export function DeleteStatementDialog({ statement, onDeleted }: { statement: StatementDetails; onDeleted?: () => void }) {
  return (
    <DeleteDialog
      what="statement"
      name={`The statement from ${periodOf(statement)}`}
      send={() => deleteStatement(statement.id)}
      {...(onDeleted && { onDeleted })}
    >
      <p className="mt-2">No entry is deleted. The entries that you have ticked stay ticked for the next statement.</p>
    </DeleteDialog>
  );
}

function Statements({ account }: { account: Account }) {
  const { data: { statements, changes } } = useSuspenseQuery(statementsQuery(account.id));
  const begin = useNewStatement();
  const navigate = useNavigate();
  const current = statements.find(({ status }) => status === "in_progress");
  return (
    <Page
      title="Reconciliation"
      help="reconciliation"
      heading={<bdi>{account.name}</bdi>}
      tabs={
        <Link to="/reconciliation" className="text-accent hover:underline">
          All accounts
        </Link>
      }
      actions={
        <>
          <Button onClick={() => void navigate(`/accounts/${account.id}`)}>Register</Button>
          <Button
            look="primary"
            onClick={() => {
              if (current) void navigate(`/reconciliation/${account.id}/${current.id}`);
              else begin(account);
            }}
          >
            {!current && <Plus aria-hidden="true" />}
            {current ? "Continue" : "New statement"}
          </Button>
        </>
      }
    >
      <Changes changes={changes} currency={account.currency_code}>
        <p className="mt-1">Open the statements that have to be checked again to see whether they still add up.</p>
      </Changes>
      {statements.length === 0 ? (
        <>
          <p className="mb-3 max-w-xl text-slate-600">
            This account was not reconciled yet. Take a statement of the bank, and choose &quot;New statement&quot;.
          </p>
          <HowTo isOpen />
        </>
      ) : (
        <table className={cn(TABLE, "max-w-6xl")}>
          <thead>
            <tr>
              <th className={HEAD}>Statement</th>
              <th className={HEAD_AMOUNT}>Opening balance</th>
              <th className={HEAD_AMOUNT}>Closing balance</th>
              <th className={cn(HEAD, "w-20 text-right")}>Entries</th>
              <th className={cn(HEAD_AMOUNT, "w-28")}>Difference</th>
              <th className={cn(HEAD, "w-72")}>State</th>
              <th className={HEAD_MENU}>
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {statements.map((statement) => (
              <StatementRow key={statement.id} statement={statement} currency={account.currency_code} />
            ))}
          </tbody>
        </table>
      )}
    </Page>
  );
}

/** All statements with which an account was compared, the latest first. */
export function AccountStatementsPage() {
  const { accountId } = useParams();
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const { data: states } = useSuspenseQuery(reconciliationsQuery);
  const account = accounts.find(({ id }) => String(id) === accountId);
  if (!account || !states.some(({ account_id }) => account_id === account.id)) return <MissingPage />;
  return <Statements key={account.id} account={account} />;
}
