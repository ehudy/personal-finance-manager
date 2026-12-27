import { useSuspenseQuery } from "@tanstack/react-query";
import { Check, CircleCheck, FileInput, LockOpen, Pencil, Plus, Trash2 } from "lucide-react";
import { type KeyboardEvent, type MouseEvent, type ReactNode, useCallback, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  type Account, type Completion, completeStatement, confirmStatement, getRegister, reopenStatement, type Row, type Statement,
} from "../../api/client";
import { accountsQuery, statementQuery, statementsQuery, useChange } from "../../api/queries";
import { MissingPage } from "../../app/problems";
import { Button } from "../../components/Button";
import { ConfirmDialog } from "../../components/Dialog";
import { useClose, useDialogs } from "../../components/dialogs";
import { Money } from "../../components/Money";
import { notify } from "../../components/Notices";
import { Page } from "../../components/Page";
import { cn } from "../../lib/cn";
import { formatDay, today } from "../../lib/dates";
import { formatDateTime } from "../../lib/format";
import { formatMoney, isZero } from "../../lib/money";
import { useOpenTrade } from "../investments/TradeRow";
import type { Column, ColumnId, Layout } from "../register/columns";
import { DeleteEntryDialog } from "../register/DeleteEntryDialog";
import { fieldOf } from "../register/entry";
import { EntryDialog } from "../register/EntryDialog";
import { Count, EntryTable } from "../register/EntryTable";
import { useRegisterColumns } from "../register/layout";
import { rowMenu } from "../register/rowMenu";
import type { Source } from "../register/rows";
import { Shown } from "../register/Shown";
import { useSides, useSidesFor } from "../register/sides";
import { beginChange, beginCopy, beginNew, type EntryState } from "../register/useEntry";
import { useList } from "../register/useList";
import { isFiltered } from "../register/view";
import { DeleteStatementDialog } from "./AccountStatementsPage";
import { DifferenceDialog } from "./DifferenceDialog";
import { AdjustmentNote, Changes, HowTo, periodOf, State, useIsDebt } from "./parts";
import { StatementDialog } from "./StatementDialog";
import { useTicks } from "./useTicks";

/** What says nothing here, because a statement knows only its own amounts. */
const LEFT_OUT: readonly ColumnId[] = ["balance", "currency", "exchange_rate", "transfer_account", "clear_status"];
const TICK: Column = { id: "clear_status", name: "Tick", width: 48 };

function Figure({ name, note, children, className }: {
  name: string; note: string; children: ReactNode; className?: string;
}) {
  return (
    <div className={cn("min-w-36 rounded-md border border-slate-200 px-3 py-1", className)}>
      <dt className="text-xs font-medium text-slate-600">{name}</dt>
      <dd className="font-semibold tabular-nums">{children}</dd>
      <dd className="text-xs text-slate-500">{note}</dd>
    </div>
  );
}

/** What the bank says, what the ticked entries say, and what is still missing between them. */
function Figures({ statement, currency }: { statement: Statement; currency: string }) {
  const { opening_balance, closing_balance, cleared_balance, difference, entries, statement_end } = statement;
  const fits = isZero(difference);
  const count = entries === 1 ? "1 ticked entry" : `${entries.toLocaleString("en")} ticked entries`;
  return (
    <dl className="flex flex-wrap gap-2">
      <Figure name="Previous reconciled balance" note="where the statement begins">
        <Money amount={opening_balance} currency={currency} />
      </Figure>
      <Figure name="Statement closing date" note="the last day of the statement">{formatDay(statement_end)}</Figure>
      <Figure name="Statement closing balance" note="what the bank says">
        <Money amount={closing_balance} currency={currency} />
      </Figure>
      <Figure name="Cleared transaction balance" note={`previous balance and ${count}`}>
        <Money amount={cleared_balance} currency={currency} />
      </Figure>
      <Figure
        name="Remaining difference"
        note={fits ? "everything matches" : "has to become 0.00"}
        className={fits ? "border-emerald-600 bg-emerald-50" : "border-amber-400 bg-amber-50"}
      >
        {fits ? (
          <span className="inline-flex items-center gap-1 text-emerald-800">
            <CircleCheck aria-hidden="true" className="size-4" />
            {formatMoney(difference, currency)}
          </span>
        ) : (
          <Money amount={difference} currency={currency} />
        )}
      </Figure>
    </dl>
  );
}

/** Asks before a completed statement can be changed again. */
function ReopenDialog({ statement }: { statement: Statement }) {
  const close = useClose();
  const change = useChange(() => reopenStatement(statement.id));
  return (
    <ConfirmDialog
      title="Open this statement again?"
      action="Open again"
      problem={change.error}
      isBusy={change.isPending}
      onClose={close}
      onConfirm={() => {
        change.start(undefined, { onSuccess: close });
      }}
    >
      The entries stay ticked, but they are no longer reconciled until you complete the statement again.
    </ConfirmDialog>
  );
}

function StatementTable({ statement, account }: { statement: Statement; account: Account }) {
  const { id, status, statement_end } = statement;
  const isOpen = status === "in_progress";
  const navigate = useNavigate();
  const dialogs = useDialogs();
  const sides = useSides(account);
  const sidesFor = useSidesFor();
  const isDebt = useIsDebt()(account);
  const openTrade = useOpenTrade();
  const { shown, isSending, tick, tickAll } = useTicks(id);
  const { data: { reconciled_balance } } = useSuspenseQuery(statementsQuery(account.id));

  const usual = useRegisterColumns(account);
  const all = useMemo(() => {
    const columns = usual.filter((one) => !LEFT_OUT.includes(one.id)).map(({ isExtra, ...column }) => column);
    return isOpen ? [TICK, ...columns] : columns;
  }, [usual, isOpen]);
  const [layout, onLayout] = useState<Layout | null>(null);
  const source = useMemo<Source>(() => ({
    key: ["statement-entries", id, status, statement_end],
    load: (view, page, signal) => {
      const own = isOpen ? { unreconciled_until: statement_end } : { reconciliation_id: id };
      return getRegister(account.id)({ ...view, ...own }, page, signal);
    },
    usual: { column: "date", descending: false },
    beginsAtTop: true,
  }), [id, status, statement_end, isOpen, account.id]);
  const list = useList({ source, all, layout, onLayout });
  const { rows } = list;

  const isTicked = (row: Row) => shown.get(row.id) ?? row.clear_status === "cleared";
  const toggle = (row: Row) => {
    tick(row.id, !isTicked(row));
  };

  const send = (seen: Completion) => (isOpen ? completeStatement(id, seen) : confirmStatement(id, seen));
  const complete = useChange(send);
  function finish() {
    if (isSending) return;
    const onSuccess = () => {
      notify("The statement is completed.");
      void navigate(`/reconciliation/${account.id}`);
    };
    const { difference } = statement;
    if (isZero(difference)) complete.start({ difference, note: null, adjustment: null }, { onSuccess, onError: notify });
    else dialogs.open(<DifferenceDialog statement={statement} account={account} send={send} onSaved={onSuccess} />);
  }

  function openEntry(state: EntryState, column?: ColumnId, row?: Row) {
    dialogs.open(
      <EntryDialog
        initial={state}
        field={row && column ? fieldOf(row, column) : null}
        onSaved={(number) => {
          list.reveal(number);
          list.focus();
        }}
      />,
    );
  }
  function edit(row: Row, column?: ColumnId) {
    if (row.trade !== null) openTrade(row, list.focus);
    else openEntry(beginChange(row, sidesFor(row.entered_in ?? account.id)), column, row);
  }

  const content = useCallback((row: Row, { id: column }: Column) => {
    if (column !== "clear_status") return <Shown row={row} column={column} sides={sides} account={account.id} />;
    const isOn = shown.get(row.id) ?? row.clear_status === "cleared";
    return (
      <span
        role="checkbox"
        aria-checked={isOn}
        aria-label="On the statement"
        data-tick={row.id}
        className="-mx-2 flex h-full cursor-pointer items-center justify-center"
      >
        <span className={cn("flex size-4 items-center justify-center rounded-sm border", isOn ? "border-accent bg-accent text-white" : "border-edge bg-white")}>
          {isOn && <Check aria-hidden="true" className="size-3.5" strokeWidth={3} />}
        </span>
      </span>
    );
  }, [sides, account.id, shown]);

  /** A click on the box ticks the entry at once. Elsewhere in the row, a click only goes there. */
  function handleClick(event: MouseEvent) {
    const box = event.target instanceof Element ? event.target.closest<HTMLElement>("[data-tick]") : null;
    const index = box && rows ? rows.indexOf((row) => String(row.id) === box.dataset.tick) : null;
    const row = index === null ? undefined : rows?.at(index);
    if (index === null || row === undefined) return;
    event.stopPropagation();
    list.goTo({ index, column: "clear_status" });
    toggle(row);
  }

  function handleKey(event: KeyboardEvent) {
    const isInRow = event.target instanceof Element && event.target.closest("[data-cell]") !== null;
    if (!isOpen || event.key !== " " || !isInRow || list.row === undefined) return;
    event.preventDefault();
    if (!event.repeat) toggle(list.row);
  }

  const filtered = rows !== null && isFiltered(rows.wantedView);
  return (
    <Page
      title="Reconciliation"
      help="reconciliation"
      fillsWindow
      heading={
        <>
          <bdi>{account.name}</bdi>
          <span className="ml-3 text-base font-normal text-slate-600">Statement from {periodOf(statement)}</span>
        </>
      }
      tabs={
        <Link to={`/reconciliation/${account.id}`} className="text-accent hover:underline">
          All statements
        </Link>
      }
      actions={
        isOpen ? (
          <>
            <Button
              onClick={() => {
                dialogs.open(
                  <StatementDialog account={account} known={statement} target={id} reconciled={reconciled_balance} isDebt={isDebt} />,
                );
              }}
            >
              <Pencil aria-hidden="true" />
              Change the statement
            </Button>
            <Button
              onClick={() => {
                dialogs.open(
                  <DeleteStatementDialog
                    statement={statement}
                    onDeleted={() => void navigate(`/reconciliation/${account.id}`, { replace: true })}
                  />,
                );
              }}
            >
              <Trash2 aria-hidden="true" />
              Delete
            </Button>
          </>
        ) : (
          statement.is_latest && (
            <Button
              onClick={() => {
                dialogs.open(<ReopenDialog statement={statement} />);
              }}
            >
              <LockOpen aria-hidden="true" />
              Open again
            </Button>
          )
        )
      }
    >
      <Changes changes={statement.changes} currency={account.currency_code} />
      {isOpen && <HowTo />}
      <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-2">
        <Figures statement={statement} currency={account.currency_code} />
        <div className="ml-auto flex flex-wrap items-center gap-2">
          {isOpen && (
            <>
              <Button disabled={filtered} title="All entries in this list" onClick={() => { tickAll(true); }}>
                Tick all
              </Button>
              <Button disabled={filtered} title="All entries in this list" onClick={() => { tickAll(false); }}>
                Untick all
              </Button>
            </>
          )}
          {status === "completed" ? (
            <p className="text-sm">
              <State statement={statement} />
              <span className="ml-2 text-slate-600">{statement.completed_at && formatDateTime(statement.completed_at)}</span>
            </p>
          ) : (
            <Button look="primary" isBusy={isSending || complete.isPending} onClick={finish}>
              {isOpen ? "Complete" : "Accept the changes"}
            </Button>
          )}
        </div>
      </div>
      {isOpen && reconciled_balance !== statement.opening_balance && (
        <p className="mb-2 text-sm text-amber-900">
          The entries that are reconciled so far lead to {formatMoney(reconciled_balance, account.currency_code)}, and not to the
          previous balance of this statement. Perhaps an earlier statement is missing or was completed with a difference.
        </p>
      )}
      {statement.adjustment !== null && (
        <p className="mb-2 text-sm text-slate-600">
          <AdjustmentNote statement={statement} currency={account.currency_code} />
        </p>
      )}
      {statement.note !== null && (
        <p className="mb-2 text-sm text-slate-600">
          Reason for the difference: <bdi>{statement.note}</bdi>
        </p>
      )}
      <div
        className="contents"
        onClickCapture={(event) => {
          if (isOpen) handleClick(event);
        }}
      >
        <EntryTable
          list={list}
          label={`Entries for the statement of ${account.name}`}
          nothing={isOpen ? "There are no open entries up to the end of this statement." : "No entry belongs to this statement."}
          content={content}
          onGo={list.goTo}
          onKeyDownCapture={handleKey}
          onOpen={(row, column, key) => {
            if (key) return; // nothing is typed here
            if (column === "clear_status") toggle(row);
            else edit(row, column);
          }}
          menu={(row) =>
            rowMenu(row, sides, undefined, {
              edit: () => {
                edit(row);
              },
              duplicate: () => {
                if (row.trade !== null) openTrade(row, list.reveal, true);
                else openEntry(beginCopy(row, formatDay(today()), sidesFor));
              },
              goTo: (to) => void navigate(`/accounts/${to}`, { state: { transactionId: row.transaction_id } }),
              remove: () => {
                dialogs.open(<DeleteEntryDialog row={row} sides={sides} onDeleted={list.focus} />);
              },
            })
          }
        >
          {isOpen ? "Tick every entry that is on the statement, with a click or with the space bar." : "The entries of this statement."}
        </EntryTable>
      </div>
      <div className="mt-2 flex min-h-7 flex-wrap items-center gap-3 text-sm">
        {isOpen && (
          <>
            <Button size="small" onClick={() => { openEntry(beginNew(account.id, statement_end < today() ? statement_end : today())); }}>
              <Plus aria-hidden="true" />
              New entry
            </Button>
            <Button size="small" onClick={() => void navigate(`/import/new?account=${account.id}`)}>
              <FileInput aria-hidden="true" />
              Compare with a file of the bank
            </Button>
            {statement.earlier_entries > 0 && (
              <p className="text-slate-600">
                {statement.earlier_entries === 1 ? "1 open entry is" : `${statement.earlier_entries.toLocaleString("en")} open entries are`}{" "}
                older than this statement.
              </p>
            )}
          </>
        )}
        <Count list={list} currency={account.currency_code} />
      </div>
    </Page>
  );
}

/** One statement: the user ticks its entries, or sees what belonged to it. */
export function StatementPage() {
  const { accountId, id } = useParams();
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const { data: statement } = useSuspenseQuery(statementQuery(Number.parseInt(id ?? "", 10) || 0));
  const account = accounts.find((one) => String(one.id) === accountId);
  if (!account || statement.account_id !== account.id) return <MissingPage />;
  return <StatementTable key={`${statement.id} ${statement.status}`} statement={statement} account={account} />;
}
