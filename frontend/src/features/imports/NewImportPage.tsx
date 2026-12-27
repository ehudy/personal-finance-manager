import { keepPreviousData, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { type Account, type FileMapping, type FilePreview, importFile, previewFile } from "../../api/client";
import { accountsQuery, reconciliationsQuery, useChange } from "../../api/queries";
import { Button } from "../../components/Button";
import { SelectField, TextField } from "../../components/fields";
import { notify } from "../../components/Notices";
import { Page } from "../../components/Page";
import { ProblemBox } from "../../components/ProblemBox";
import { BODY_ROW, CELL, HEAD, HEAD_AMOUNT, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay } from "../../lib/dates";
import { formatDateTime } from "../../lib/format";
import { formatMoney, isNegative, isZero, negate } from "../../lib/money";
import { byName } from "../../lib/sort";
import { Columns } from "./Columns";
import { type ChosenFile, letterFor, readFile } from "./file";
import { number, STATES } from "./parts";

type Wish = { mapping: FileMapping | null; sheet: string | null };
const PROPOSE: Wish = { mapping: null, sheet: null };

const LOOKS: Readonly<Partial<Record<FilePreview["rows"][number]["state"], string>>> = {
  error: "text-red-700", ignored: "text-slate-500", duplicate: "text-slate-500",
};

/** How the application understands the rows. */
function Rows({ rows, currency }: { rows: FilePreview["rows"]; currency: string }) {
  return (
    <div className="max-h-105 overflow-y-auto rounded-md border border-slate-200">
      <table className={TABLE} aria-label="Rows of the file">
        <thead className="sticky top-0">
          <tr>
            <th className={cn(HEAD, "w-14 text-right")}>Row</th>
            <th className={cn(HEAD, "w-28")}>Date</th>
            <th className={HEAD}>Description</th>
            <th className={cn(HEAD, "w-28")}>Reference</th>
            <th className={cn(HEAD_AMOUNT, "w-32")}>Out ({currency})</th>
            <th className={cn(HEAD_AMOUNT, "w-32")}>In ({currency})</th>
            <th className={cn(HEAD, "w-[26%]")}>State</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ number: place, state, reason, date, amount, reference, description }) => (
            <tr key={place} className={cn(BODY_ROW, LOOKS[state])}>
              <td className={cn(CELL, NUMBER)}>{place}</td>
              <td className={cn(CELL, "tabular-nums")}>{date && formatDay(date)}</td>
              <td className={CELL}>
                <bdi>{description}</bdi>
              </td>
              <td className={CELL}>
                <bdi>{reference}</bdi>
              </td>
              <td className={cn(CELL, NUMBER)}>{amount !== null && isNegative(amount) && formatMoney(negate(amount))}</td>
              <td className={cn(CELL, NUMBER)}>{amount !== null && !isNegative(amount) && formatMoney(amount)}</td>
              <td className={CELL}>{state === "new" ? "" : (reason ?? STATES[state])}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** The first rows exactly as they stand in the file. */
function Beginning({ rows }: { rows: FilePreview["beginning"] }) {
  const columns = Math.max(0, ...rows.map((row) => row.length));
  return (
    <details className="mt-3">
      <summary className="w-fit text-accent">The first rows as they are in the file</summary>
      <div className="mt-2 overflow-x-auto rounded-md border border-slate-200">
        <table className="text-sm">
          <thead>
            <tr>
              <th className={HEAD}><span className="sr-only">Row</span></th>
              {Array.from({ length: columns }, (_, column) => (
                <th key={column} className={HEAD}>{letterFor(column)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(0, 25).map((row, index) => (
              <tr key={index} className={BODY_ROW}>
                <td className={cn(CELL, NUMBER, "text-slate-500")}>{index + 1}</td>
                {row.map((cell, column) => (
                  <td key={column} className={cn(CELL, "max-w-80 truncate whitespace-nowrap")}>
                    <bdi>{cell}</bdi>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

/** How many transactions there are, and what they add up to, so that the user can compare it with the statement. */
function Totals({ preview, currency }: { preview: FilePreview; currency: string }) {
  const { counts, money_in, money_out, date_from, date_to } = preview;
  const others = [
    counts.duplicate > 0 && number(counts.duplicate, "row was already imported", "rows were already imported"),
    counts.ignored > 0 && number(counts.ignored, "row is no transaction", "rows are no transactions"),
  ].filter(Boolean);
  return (
    <p className="mb-2">
      <strong className="font-semibold">{number(counts.new + counts.duplicate, "transaction", "transactions")}</strong>
      {date_from && date_to && ` from ${formatDay(date_from)} to ${formatDay(date_to)}`}
      {(!isZero(money_out) || !isZero(money_in)) && `, ${formatMoney(money_out, currency)} out and ${formatMoney(money_in, currency)} in`}.{" "}
      {others.length > 0 && <span className="text-slate-600">{others.join(", ")}. </span>}
      {counts.error > 0 && (
        <span className="text-red-700">
          {number(counts.error, "row cannot be read, and will not be imported.", "rows cannot be read, and will not be imported.")}
        </span>
      )}
    </p>
  );
}

function FileForm({ account, file }: { account: Account; file: ChosenFile }) {
  const navigate = useNavigate();
  const [wish, setWish] = useState(PROPOSE);
  const [name, setName] = useState<string | null>(null);
  const source = { account_id: account.id, file_name: file.name, content: file.content };
  const { data: preview, error, isFetching } = useQuery({
    queryKey: ["preview", account.id, file.id, wish],
    queryFn: ({ signal }) => previewFile({ ...source, ...wish, encoding: null }, signal),
    placeholderData: keepPreviousData,
    gcTime: 0,
    staleTime: "static", // importing changes what the server knows, but the whole file is not sent again for that
  });
  const change = useChange(importFile);
  if (preview === undefined) return error ? <ProblemBox problem={error} className="max-w-2xl" /> : <p>Reading the file ...</p>;
  const mapping = wish.mapping ?? preview.mapping;
  const template = name ?? preview.template ?? "";
  const problem = change.error ?? error;
  return (
    <>
      <h2 className="mb-2 font-semibold">What the columns mean</h2>
      <Columns
        preview={preview}
        mapping={mapping}
        onChange={(changes) => {
          setWish({ mapping: { ...mapping, ...changes }, sheet: null });
        }}
        onSheet={(sheet) => {
          setWish({ mapping: null, sheet });
        }}
      />
      <Beginning rows={preview.beginning} />
      <h2 className="mt-5 mb-2 font-semibold">What will be imported</h2>
      {preview.imported_at !== null && (
        <p className="mb-2 max-w-3xl rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-amber-900">
          This file was already imported on {formatDateTime(preview.imported_at)}. Nothing is added twice: rows that are
          done stay done.
        </p>
      )}
      <Totals preview={preview} currency={account.currency_code} />
      <Rows rows={preview.rows} currency={account.currency_code} />
      {problem && <ProblemBox problem={problem} className="mt-3 max-w-2xl" />}
      <form
        className="mt-4 flex max-w-2xl flex-wrap items-end gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          if (isFetching || error) return;
          change.start({ ...source, mapping, template_name: template.trim() || null }, {
            onSuccess: ({ id }) => void navigate(`/import/${id}`, { replace: true }),
          });
        }}
      >
        <div className="w-80">
          <TextField label="Remember the columns as (optional)" value={template} onChange={setName} />
        </div>
        <Button type="submit" look="primary" isBusy={change.isPending || isFetching} disabled={error !== null}>
          Continue
        </Button>
        <p className="w-full text-sm text-slate-600">
          The next step compares the rows with your register. No entry is added or changed yet.
        </p>
      </form>
    </>
  );
}

/** Choosing a file of the bank, and checking what its columns mean. */
export function NewImportPage() {
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const { data: states } = useSuspenseQuery(reconciliationsQuery);
  const [params, setParams] = useSearchParams();
  const [file, setFile] = useState<ChosenFile | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const usable = accounts
    .filter(({ id, is_archived }) => !is_archived && states.some(({ account_id }) => account_id === id))
    .sort(byName);
  const account = usable.find(({ id }) => String(id) === params.get("account")) ?? null;

  function take(chosen: File | undefined) {
    if (chosen !== undefined) readFile(chosen).then(setFile, notify);
  }

  return (
    <Page
      title="Import a statement"
      help="importing-a-statement"
      tabs={
        <Link to="/import" className="text-accent hover:underline">
          All imports
        </Link>
      }
    >
      <div className="mb-5 flex flex-wrap items-end gap-3">
        <div className="w-72">
          <SelectField
            label="Account"
            value={account ? String(account.id) : ""}
            options={usable.map(({ id, name, currency_code }) => ({ value: String(id), label: `${name} (${currency_code})` }))}
            onChange={(value) => {
              setParams({ account: value }, { replace: true });
            }}
          />
        </div>
        <input
          ref={input}
          type="file"
          accept=".csv,.txt,.tsv,.xlsx,.xlsm"
          aria-label="File of the bank"
          tabIndex={-1}
          className="sr-only"
          onChange={(event) => {
            take(event.target.files?.[0]);
            event.target.value = ""; // so that the same file can be chosen again
          }}
        />
        <Button look={file ? "secondary" : "primary"} disabled={account === null} onClick={() => input.current?.click()}>
          <FileUp aria-hidden="true" />
          {file ? "Another file ..." : "Choose a file ..."}
        </Button>
        {file && <bdi className="pb-1.5">{file.name}</bdi>}
      </div>
      {usable.length === 0 && <p className="text-slate-600">There is no account yet that has statements.</p>}
      {account && file ? (
        <FileForm key={`${account.id} ${file.id}`} account={account} file={file} />
      ) : (
        <p className="max-w-xl text-slate-600">
          Download the transactions from the website of your bank as CSV or as Excel (.xlsx), and choose the file here. It
          stays on this computer, and is not changed. An old Excel file (.xls) has to be saved as .xlsx first.
        </p>
      )}
    </Page>
  );
}
