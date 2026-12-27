import { useSuspenseQuery } from "@tanstack/react-query";
import { CircleCheck, Undo2 } from "lucide-react";
import { type ReactNode, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  type Account, createMissing, type EntryFields, type EntryOnStatement, type EntryText as TypedEntry, getCandidates, ignoreRows, type ImportDetails, type ImportRow,
  matchRows, undoImport, unmatchRows,
} from "../../api/client";
import { accountsQuery, importQuery, payeesQuery, preferencesQuery, useChange } from "../../api/queries";
import { MissingPage } from "../../app/problems";
import { Button } from "../../components/Button";
import { ConfirmDialog } from "../../components/Dialog";
import { useClose, useCloseUnless, useDialogs } from "../../components/dialogs";
import { Money } from "../../components/Money";
import { notify } from "../../components/Notices";
import { Page } from "../../components/Page";
import { BODY_ROW, CELL, HEAD, HEAD_AMOUNT, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay } from "../../lib/dates";
import { EntryDialog } from "../register/EntryDialog";
import { prepare } from "../register/payees";
import { useSides } from "../register/sides";
import { beginWith } from "../register/useEntry";
import { CandidatesDialog } from "./CandidatesDialog";
import { MissingRows } from "./Missing";
import { EntryText, number, STATES, summaryOf, useNextDecision, useParts } from "./parts";
import { type Suggested, SuggestedRows } from "./Suggested";

function Part({ title, hint, actions, children }: { title: string; hint?: ReactNode; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="mb-7">
      <div className="mb-2 flex min-h-8 flex-wrap items-center gap-x-4 gap-y-1">
        <h2 className="text-base font-semibold">{title}</h2>
        {hint && <p className="text-sm text-slate-600">{hint}</p>}
        <div className="ml-auto flex gap-2">{actions}</div>
      </div>
      {children}
    </section>
  );
}

function UndoDialog({ details }: { details: ImportDetails }) {
  const close = useClose();
  const change = useChange(() => undoImport(details.id));
  const cancel = useCloseUnless(change.isRunning);
  const { created, matched } = details.counts;
  return (
    <ConfirmDialog
      title={change.error ? "Not undone" : "Undo this import?"}
      action="Undo the import"
      look="danger"
      problem={change.error}
      isBusy={change.isPending}
      onClose={cancel}
      onConfirm={() => {
        change.start(undefined, {
          onSuccess: () => {
            close();
            notify("The import was undone.");
          },
        });
      }}
    >
      <p>
        {created > 0
          ? `${number(created, "entry that was added goes", "entries that were added go")} to the recycle bin.`
          : "No entry was added by this import."}
        {matched > 0 && ` ${number(matched, "matched entry stays", "matched entries stay")} in the register, but not ticked any more.`}
      </p>
    </ConfirmDialog>
  );
}

/** Entries of the same days that the bank does not mention. */
function OnlyInRegister({ entries, count, accountId }: { entries: readonly EntryOnStatement[]; count: number; accountId: number }) {
  return (
    <>
      <table className={cn(TABLE, "max-w-4xl")} aria-label="Entries that are not in the file">
        <thead>
          <tr>
            <th className={HEAD}>Entry</th>
            <th className={cn(HEAD_AMOUNT, "w-32")}>Amount</th>
            <th className={cn(HEAD, "w-36")}><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {entries.map((entry) => (
            <tr key={entry.posting_id} className={BODY_ROW}>
              <td className={CELL}><EntryText entry={entry} /></td>
              <td className={cn(CELL, NUMBER)}><Money amount={entry.amount} /></td>
              <td className={cn(CELL, "text-right")}>
                <Link to={`/accounts/${accountId}`} state={{ transactionId: entry.transaction_id }} className="text-accent hover:underline">
                  Show in register
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {count > entries.length && <p className="mt-2 text-sm text-slate-600">And {(count - entries.length).toLocaleString("en")} more.</p>}
    </>
  );
}

/** What was decided. A match and an ignored row can be taken back. */
function DoneRows({ rows, isBusy, label = "Rows that are done", onOpen }: {
  rows: readonly ImportRow[]; isBusy: boolean; label?: string; onOpen?: (row: ImportRow) => void;
}) {
  const { shown, more } = useParts(rows, 100);
  return (
    <>
      <table className={TABLE} aria-label={label}>
        <thead>
          <tr>
            <th className={cn(HEAD, "w-14 text-right")}>Row</th>
            <th className={cn(HEAD, "w-26")}>Date</th>
            <th className={HEAD}>In the file</th>
            <th className={cn(HEAD_AMOUNT, "w-30")}>Amount</th>
            <th className={cn(HEAD, "w-36")}>State</th>
            <th className={HEAD}>Entry</th>
            <th className={cn(HEAD, "w-28")}><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {shown.map((row) => (
            <tr key={row.id} className={BODY_ROW}>
              <td className={cn(CELL, NUMBER, "text-slate-500")}>{row.number}</td>
              <td className={cn(CELL, "tabular-nums")}>{row.date && formatDay(row.date)}</td>
              <td className={CELL}>
                <bdi>{row.description ?? row.cells.filter(Boolean).join(", ")}</bdi>
              </td>
              <td className={cn(CELL, NUMBER)}>{row.amount && <Money amount={row.amount} />}</td>
              <td className={cn(CELL, row.state === "error" ? "text-red-700" : "text-slate-600")}>{STATES[row.state]}</td>
              <td className={CELL}>{row.entry ? <EntryText entry={row.entry} /> : <span className="text-slate-600">{row.reason}</span>}</td>
              <td className="px-2 py-0.5 text-right">
                {onOpen && (row.state === "matched" || (row.state === "ignored" && row.amount !== null && row.date !== null && row.reason === null)) && (
                  <Button
                    size="small"
                    look="quiet"
                    isBusy={isBusy}
                    aria-label={`Take back row ${row.number}`}
                    onClick={() => { onOpen(row); }}
                  >
                    Take back
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {more}
    </>
  );
}

function Deciding({ details, account }: { details: ImportDetails; account: Account }) {
  const { id, rows, unmatched, unmatched_count, reconciliation_id, is_undone, counts } = details;
  const navigate = useNavigate();
  const dialogs = useDialogs();
  const { data: payees } = useSuspenseQuery(payeesQuery);
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const { data: { base_currency: base } } = useSuspenseQuery(preferencesQuery);
  const sides = useSides(account);
  const change = useChange((send: () => Promise<null>) => send());
  const isBusy = change.isPending;
  const decisions = useNextDecision();
  /** Rows whose suggestion the user has refused. */
  const [refused, setRefused] = useState<ReadonlySet<number>>(new Set());

  const open = is_undone ? [] : rows.filter(({ state }) => state === "new");
  const suggested = open.filter((row): row is Suggested => row.suggestion !== null && !refused.has(row.id));
  const missing = open.filter((row) => row.suggestion === null || refused.has(row.id));
  const certain = suggested.filter(({ is_certain }) => is_certain);
  const unreadable = is_undone ? [] : rows.filter(({ state }) => state === "error");
  const done = is_undone ? rows : rows.filter(({ state }) => state !== "new" && state !== "error");
  const free = [...unmatched, ...open.flatMap((row) => (row.suggestion && refused.has(row.id) ? [row.suggestion] : []))];

  const send = (action: () => Promise<null>, message?: string) => {
    const onSuccess = () => {
      if (message) notify(message);
    };
    change.start(action, { onSuccess, onError: notify });
  };
  const match = (chosen: readonly Suggested[]) => {
    send(
      () => matchRows(id, chosen.map((row) => ({ row_id: row.id, posting_id: row.suggestion.posting_id }))),
      chosen.length > 1 ? `${number(chosen.length, "row was", "rows were")} matched.` : undefined,
    );
  };
  const search = (row: ImportRow) => {
    dialogs.open(
      <CandidatesDialog
        importId={id}
        row={row}
        currency={account.currency_code}
        onChoose={({ posting_id }) => { send(() => matchRows(id, [{ row_id: row.id, posting_id }])); }}
      />,
    );
  };
  const add = (entries: { row: ImportRow; fields: EntryFields }[], knowsPayee: boolean) => {
    const missingEntries = entries.map(({ row, fields }) => ({
      row_id: row.id, knows_payee: knowsPayee, entry: { ...fields, request_id: crypto.randomUUID() },
    }));
    send(() => createMissing(id, missingEntries), entries.length > 1 ? `${number(entries.length, "entry was", "entries were")} added.` : undefined);
  };

  /** Saves the entry in the usual window, and matches it afterwards. */
  function openDetails(row: ImportRow, entry: TypedEntry) {
    dialogs.open(
      <EntryDialog
        initial={beginWith({ id: crypto.randomUUID(), accountId: account.id, target: null, entry })}
        onSaved={(transactionId) => {
          getCandidates(id, row.id).then((entries) => {
            const own = entries.find(({ transaction_id }) => transaction_id === transactionId);
            if (own) send(() => matchRows(id, [{ row_id: row.id, posting_id: own.posting_id }]));
            else notify("The entry was saved. It has another amount or account than the row, so they were not matched.");
          }, notify);
        }}
      />,
    );
  }

  return (
    <Page
      title="Import a statement"
      help="importing-a-statement"
      heading={
        <>
          <bdi>{account.name}</bdi>
          <span className="ml-3 text-base font-normal text-slate-600"><bdi>{details.file_name}</bdi></span>
        </>
      }
      tabs={
        <Link to="/import" className="text-accent hover:underline">
          All imports
        </Link>
      }
      actions={
        <>
          {!is_undone && (
            <Button onClick={() => { dialogs.open(<UndoDialog details={details} />); }}>
              <Undo2 aria-hidden="true" />
              Undo the import ...
            </Button>
          )}
          <Button
            look={open.length === 0 ? "primary" : "secondary"}
            onClick={() => void navigate(`/reconciliation/${account.id}${reconciliation_id === null ? "" : `/${reconciliation_id}`}`)}
          >
            {reconciliation_id === null ? "Reconcile this account" : "Go to the statement"}
          </Button>
        </>
      }
    >
      <p className="mb-4 text-slate-600">
        {is_undone ? "This import was undone. " : ""}
        {summaryOf(counts)}
        {details.date_from && details.date_to && `, from ${formatDay(details.date_from)} to ${formatDay(details.date_to)}`}.
      </p>
      <div {...decisions}>
        {!is_undone && open.length === 0 && unreadable.length === 0 && (
          <p className="mb-6 inline-flex items-center gap-1.5 text-emerald-800">
            <CircleCheck aria-hidden="true" className="size-4" />
            Every row of the file is done.
          </p>
        )}
        {unreadable.length > 0 && (
          <Part
            title={`Could not be read (${unreadable.length.toLocaleString("en")})`}
            hint="These rows are not in the register. Enter them yourself, or import the file again with other columns."
          >
            <DoneRows rows={unreadable} isBusy={isBusy} label="Rows that could not be read" />
          </Part>
        )}
        {suggested.length > 0 && (
          <Part
            title={`Probably already in the register (${suggested.length.toLocaleString("en")})`}
            hint="A match ticks the entry, and changes nothing else."
            actions={
              certain.length > 0 && (
                <Button look="primary" isBusy={isBusy} onClick={() => { match(certain); }}>
                  Match {certain.length === 1 ? "the one that is" : `the ${certain.length.toLocaleString("en")} that are`} certain
                </Button>
              )
            }
          >
            <SuggestedRows
              rows={suggested}
              isBusy={isBusy}
              onMatch={match}
              onSearch={search}
              onReject={(row) => { setRefused((old) => new Set(old).add(row.id)); }}
            />
          </Part>
        )}
        {missing.length > 0 && (
          <Part title={`Not in the register yet (${missing.length.toLocaleString("en")})`}>
            <MissingRows
              rows={missing}
              payees={payees}
              account={account}
              accounts={accounts}
              sides={sides}
              known={prepare(payees)}
              base={base}
              isBusy={isBusy}
              onAdd={add}
              onDetails={openDetails}
              onSearch={search}
              onIgnore={(chosen) => { send(() => ignoreRows(id, chosen.map((row) => row.id), true)); }}
            />
          </Part>
        )}
        {free.length > 0 && !is_undone && (
          <Part
            title={`Only in the register (${(unmatched_count + free.length - unmatched.length).toLocaleString("en")})`}
            hint="They are not in the file. Perhaps they come with the next statement, or were entered twice."
          >
            <OnlyInRegister entries={free} count={unmatched_count + free.length - unmatched.length} accountId={account.id} />
          </Part>
        )}
        {done.length > 0 && (
          <Part title={`${is_undone ? "Rows of the file" : "Done"} (${done.length.toLocaleString("en")})`}>
            <DoneRows
              rows={done}
              isBusy={isBusy}
              {...(!is_undone && {
                onOpen: (row: ImportRow) => {
                  send(() => (row.state === "ignored" ? ignoreRows(id, [row.id], false) : unmatchRows(id, [row.id])));
                },
              })}
            />
          </Part>
        )}
      </div>
    </Page>
  );
}

/** Compares the rows of a file with the register. The user decides about every row. */
export function ImportPage() {
  const { id } = useParams();
  const { data: details } = useSuspenseQuery(importQuery(Number.parseInt(id ?? "", 10) || 0));
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const account = accounts.find((one) => one.id === details.account_id);
  return account ? <Deciding key={details.id} details={details} account={account} /> : <MissingPage />;
}
