import { keepPreviousData, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { FileUp, X } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { ApiProblem, importQuicken, previewQuicken, type QuickenChoices, type QuickenPreview } from "../../api/client";
import { currenciesQuery, preferencesQuery, useChange } from "../../api/queries";
import { Button, IconButton } from "../../components/Button";
import { CheckField, ChoiceField, SelectField } from "../../components/fields";
import { notify } from "../../components/Notices";
import { Page } from "../../components/Page";
import { ProblemBox } from "../../components/ProblemBox";
import { Section } from "../../components/Section";
import { BODY_ROW, CELL, HEAD, HEAD_AMOUNT, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay } from "../../lib/dates";
import { formatMoney } from "../../lib/money";
import { type ChosenFile, readFile } from "../imports/file";
import { number } from "../imports/parts";
import { PlannedAccounts } from "./PlannedAccounts";
import { Notes, Review } from "./Review";

const NOTHING: QuickenChoices = {
  encoding: null, date_order: null, currency_code: null, accounts: [], with_similar: false, shares_without_cost: false,
};
const LIMIT = { megabytes: 20, advice: "Export and import the accounts one after the other." };
const ENCODINGS: Readonly<Record<QuickenPreview["encoding"], string>> = {
  "utf-8": "Unicode", "utf-16": "Unicode (UTF-16)", cp1255: "Hebrew Windows", cp1252: "Western Windows",
};
const STATES: Readonly<Record<QuickenPreview["entries"][number]["state"], string>> = {
  new: "New", known: "Already imported", changed: "Changed in Quicken", matched: "Already here", merged: "Other side of a transfer",
  similar: "Looks like yours", early: "Before the account begins", problem: "Not possible",
};

interface Settings {
  preview: QuickenPreview;
  choices: QuickenChoices;
  onChange: (changes: Partial<QuickenChoices>) => void;
}

/** What the files do not say for sure. */
function Reading({ preview, choices, onChange }: Settings) {
  const { data: currencies } = useSuspenseQuery(currenciesQuery);
  const { data: preferences } = useSuspenseQuery(preferencesQuery);
  const examples = (order: "as_day" | "as_month") =>
    preview.dates
      .filter((date) => date[order] !== null)
      .slice(0, 3)
      .map((date) => `${date.text} is ${formatDay(date[order] ?? "")}`)
      .join(", ");
  return (
    <div className="grid max-w-4xl grid-cols-[repeat(auto-fit,minmax(18rem,1fr))] items-start gap-x-8 gap-y-4">
      {preview.date_is_certain ? (
        <p>
          <span className="mb-1 block text-sm font-medium text-slate-600">Dates</span>
          The {preview.date_order} comes first, as the dates themselves show: {examples(preview.date_order === "day" ? "as_day" : "as_month")}.
        </p>
      ) : (
        <ChoiceField
          label="Which dates are right?"
          name="date-order"
          value={choices.date_order ?? ""}
          choices={[
            { value: "month", label: "The month comes first", explanation: examples("as_month") },
            { value: "day", label: "The day comes first", explanation: examples("as_day") },
          ]}
          onChange={(value) => { onChange({ date_order: value || null }); }}
        />
      )}
      {preview.letters.length > 0 && (
        <ChoiceField
          label="Which texts are right?"
          name="letters"
          value={preview.encoding}
          choices={preview.letters.map(({ encoding, samples }) => ({
            value: encoding, label: ENCODINGS[encoding], explanation: samples.map((sample) => `\u2068${sample}\u2069`).join(" · "),
          }))}
          onChange={(encoding) => { onChange({ encoding }); }}
        />
      )}
      <SelectField
        label="Currency of new accounts"
        hint="QIF files contain no currencies. You can choose another one for each account below."
        value={choices.currency_code ?? preferences.base_currency}
        options={currencies.map(({ code, name }) => ({ value: code, label: `${code}, ${name}` }))}
        onChange={(currency_code) => { onChange({ currency_code }); }}
      />
    </div>
  );
}

function Totals({ preview }: { preview: QuickenPreview }) {
  const { new: added, transfers, known, left_out, review, categories, securities, quotes, payees } = preview;
  const lines: [string, string, boolean][] = [
    ["Will be entered", number(added, "record", "records"), true],
    ["Transfers", `${number(transfers, "transfer was", "transfers were")} found in both accounts, and will be entered once`, transfers > 0],
    ["Already here", `${number(known, "record", "records")} from an earlier import`, known > 0],
    ["Left out", number(left_out, "record", "records"), left_out > 0],
    ["To look at", number(review.length, "record", "records"), review.length > 0],
    ["Categories", number(categories.length, "category", "categories"), categories.length > 0],
    ["Payees", number(payees, "payee", "payees"), payees > 0],
    ["Securities", `${number(securities.length, "security", "securities")}, ${number(quotes, "price", "prices")}`, securities.length > 0],
  ];
  return (
    <dl className="grid w-fit grid-cols-[max-content_1fr] gap-x-6 gap-y-1">
      {lines.filter(([, , isShown]) => isShown).map(([name, text]) => (
        <div key={name} className="contents">
          <dt className="text-slate-600">{name}</dt>
          <dd>{text}</dd>
        </div>
      ))}
    </dl>
  );
}

function Categories({ categories }: Pick<QuickenPreview, "categories">) {
  return (
    <div className="mt-2 grid max-w-4xl grid-cols-2 gap-8">
      {(["expense", "income"] as const).map((kind) => (
        <div key={kind}>
          <h3 className="mb-1 font-medium text-slate-600">{kind === "expense" ? "Expenses" : "Income"}</h3>
          <ul>
            {categories.filter((one) => one.kind === kind).map(({ name, is_new }) => (
              <li key={name}>
                <bdi>{name}</bdi>
                {!is_new && <span className="text-slate-500"> (is here already)</span>}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  );
}

function Securities({ securities }: Pick<QuickenPreview, "securities">) {
  return (
    <table className={cn(TABLE, "mt-2 max-w-4xl")} aria-label="Securities">
      <thead>
        <tr>
          <th className={HEAD}>Security</th>
          <th className={cn(HEAD, "w-28")}>Symbol</th>
          <th className={cn(HEAD, "w-24")}>Currency</th>
          <th className={cn(HEAD, "w-40")}>Prices are in</th>
          <th className={cn(HEAD_AMOUNT, "w-28")}>Transactions</th>
          <th className={cn(HEAD_AMOUNT, "w-24")}>Prices</th>
        </tr>
      </thead>
      <tbody>
        {securities.map((one) => (
          <tr key={one.name} className={BODY_ROW}>
            <td className={CELL}>
              <bdi>{one.name}</bdi>
              {!one.is_new && <span className="text-slate-500"> (is here already)</span>}
            </td>
            <td className={CELL}><bdi>{one.symbol}</bdi></td>
            <td className={CELL}>{one.currency_code}</td>
            <td className={CELL}>{one.is_in_hundredths ? "Hundredths (agorot)" : one.currency_code}</td>
            <td className={cn(CELL, NUMBER)}>{one.transactions.toLocaleString("en")}</td>
            <td className={cn(CELL, NUMBER)}>{one.quotes.toLocaleString("en")}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Entries({ entries }: Pick<QuickenPreview, "entries">) {
  return (
    <div className="mt-2 max-h-105 overflow-y-auto rounded-md border border-slate-200">
      <table className={TABLE} aria-label="The first records">
        <thead className="sticky top-0">
          <tr>
            <th className={cn(HEAD, "w-28")}>Date</th>
            <th className={cn(HEAD, "w-[16%]")}>Account</th>
            <th className={cn(HEAD, "w-[20%]")}>Payee</th>
            <th className={HEAD}>Category, account or action</th>
            <th className={cn(HEAD_AMOUNT, "w-32")}>Amount</th>
            <th className={cn(HEAD, "w-48")}>State</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((one, index) => (
            <tr key={index} className={BODY_ROW}>
              <td className={cn(CELL, "tabular-nums")}>{formatDay(one.date)}</td>
              <td className={CELL}><bdi>{one.account}</bdi></td>
              <td className={CELL}><bdi>{one.payee}</bdi></td>
              <td className={CELL}><bdi>{one.text}</bdi></td>
              <td className={cn(CELL, NUMBER)}>{formatMoney(one.amount)}</td>
              <td className={CELL}>{STATES[one.state]}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Preview({ files }: { files: readonly ChosenFile[] }) {
  const navigate = useNavigate();
  const [choices, setChoices] = useState(NOTHING);
  const contents = files.map(({ name, content }) => ({ name, content }));
  const { data: preview, error, isFetching, refetch } = useQuery({
    queryKey: ["quicken-preview", files.map(({ id }) => id), choices],
    queryFn: ({ signal }) => previewQuicken({ files: contents, choices }, signal),
    placeholderData: keepPreviousData,
    gcTime: 0,
    staleTime: "static", // the files are only sent again when something else is chosen
  });
  const run = useChange(importQuicken);
  if (preview === undefined) return error ? <ProblemBox problem={error} className="max-w-2xl" /> : <p>Reading the files ...</p>;
  const change = (changes: Partial<QuickenChoices>) => { setChoices({ ...choices, ...changes }); };
  const problem = error ?? run.error;
  return (
    <>
      <Section title="How the files are read">
        <Reading preview={preview} choices={choices} onChange={change} />
      </Section>
      <Section title="Accounts" isWide>
        <PlannedAccounts planned={preview.accounts} choices={choices.accounts} onChange={(accounts) => { change({ accounts }); }} />
      </Section>
      <Section title="What will be imported" isWide>
        <Totals preview={preview} />
        <div className="mt-3 space-y-2">
          {preview.entries.length > 0 && (
            <details>
              <summary className="w-fit text-accent">
                {preview.accounts.reduce((sum, { records }) => sum + records, 0) > preview.entries.length ? `The first ${preview.entries.length} records` : "The records"}
              </summary>
              <Entries entries={preview.entries} />
            </details>
          )}
          {preview.categories.length > 0 && (
            <details>
              <summary className="w-fit text-accent">The categories</summary>
              <Categories categories={preview.categories} />
            </details>
          )}
          {preview.securities.length > 0 && (
            <details>
              <summary className="w-fit text-accent">The securities</summary>
              <Securities securities={preview.securities} />
            </details>
          )}
        </div>
      </Section>
      {(preview.review.length > 0 || choices.with_similar || choices.shares_without_cost) && (
        <Section title={`To look at (${preview.review.length.toLocaleString("en")})`} isWide>
          <div className="mb-3 space-y-1">
            {(preview.similar > 0 || choices.with_similar) && (
              <CheckField
                label="Also enter records that look like an entry you have typed yourself"
                checked={choices.with_similar}
                onChange={(with_similar) => { change({ with_similar }); }}
              />
            )}
            {preview.shares_without_cost > 0 && (
              <CheckField
                label="Add shares without a known cost with a cost of zero, so that their whole value counts as a gain"
                checked={choices.shares_without_cost}
                onChange={(shares_without_cost) => { change({ shares_without_cost }); }}
              />
            )}
          </div>
          {preview.review.length > 0 && <Review items={preview.review} />}
        </Section>
      )}
      {preview.notes.length > 0 && (
        <Section title="Good to know">
          <Notes notes={preview.notes} />
        </Section>
      )}
      <Section title="Import">
        {preview.obstacles.length > 0 && (
          <div role="status" className="mb-3 rounded-md border border-amber-300 bg-amber-50 px-3 py-2">
            <p className="font-medium">Before the import:</p>
            <Notes notes={preview.obstacles} />
          </div>
        )}
        {problem && <ProblemBox problem={problem} className="mb-3" />}
        <div className="flex items-center gap-4">
          <Button
            look="primary"
            isBusy={run.isPending || isFetching}
            disabled={preview.obstacles.length > 0 || error !== null}
            onClick={() => {
              if (isFetching) return; // the page still shows what belongs to the earlier choices
              run.start({ files: contents, choices, seen: preview.seen }, {
                onSuccess: ({ id }) => void navigate(`/import/quicken/${id}`, { replace: true }),
                onError: (refusal) => { if (refusal instanceof ApiProblem && refusal.code === "changed_meanwhile") void refetch(); },
              });
            }}
          >
            {run.isPending ? "Importing ..." : "Import"}
          </Button>
          <p role="status" className="text-slate-600">
            {run.isPending
              ? "Many years of entries take a few minutes. Leave this page open. The report appears when everything is done."
              : "First, a complete backup of your present data is made. Then everything is imported, or nothing if something goes wrong."}
          </p>
        </div>
      </Section>
    </>
  );
}

/** From the files of Quicken to the import. Nothing is saved before the last button. */
export function QuickenPage() {
  const [files, setFiles] = useState<readonly ChosenFile[]>([]);
  const input = useRef<HTMLInputElement>(null);

  function take(chosen: readonly File[]) {
    Promise.all(chosen.map((file) => readFile(file, LIMIT))).then((added) => {
      const names = new Set(added.map(({ name }) => name)); // a file that is chosen again replaces the earlier one
      setFiles((earlier) => [...earlier.filter(({ name }) => !names.has(name)), ...added]);
    }, notify);
  }

  return (
    <Page
      title="Import from Quicken"
      help="importing-from-quicken"
      tabs={
        <Link to="/import" className="text-accent hover:underline">
          All imports
        </Link>
      }
    >
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <input
          ref={input}
          type="file"
          multiple
          accept=".qif,.QIF"
          aria-label="Files of Quicken"
          tabIndex={-1}
          className="sr-only"
          onChange={(event) => {
            take([...(event.target.files ?? [])]);
            event.target.value = ""; // so that the same file can be chosen again
          }}
        />
        <Button look={files.length > 0 ? "secondary" : "primary"} onClick={() => input.current?.click()}>
          <FileUp aria-hidden="true" />
          {files.length > 0 ? "More files ..." : "Choose QIF files ..."}
        </Button>
        {files.length > 0 && (
          <ul aria-label="Chosen files" className="flex flex-wrap gap-2">
            {files.map(({ id, name }) => (
              <li key={id} className="flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 pl-2">
                <bdi>{name}</bdi>
                <IconButton label={`Remove ${name}`} onClick={() => { setFiles(files.filter((one) => one.id !== id)); }}>
                  <X />
                </IconButton>
              </li>
            ))}
          </ul>
        )}
      </div>
      {files.length > 0 ? (
        <Preview key={files.map(({ id }) => id).join(" ")} files={files} />
      ) : (
        <div className="max-w-2xl space-y-3 text-slate-600">
          <p>
            In Quicken, choose <strong>File, Export, QIF File</strong>. Take all accounts and all dates, and mark every
            box: transactions, account list, category list, and security lists. If Quicken does not offer all accounts at
            once, export them one by one, and choose all the files here together.
          </p>
          <p>
            The files stay on this computer, and are not changed. Before anything is saved, you see what was found, and
            decide which account each one becomes. Keep Quicken until the report agrees with it.
          </p>
        </div>
      )}
    </Page>
  );
}
