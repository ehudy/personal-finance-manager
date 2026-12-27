import { useSuspenseQuery } from "@tanstack/react-query";
import { ArchiveRestore, CircleCheck, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useParams } from "react-router";
import { checkBackup, type QuickenReport } from "../../api/client";
import { quickenImportQuery, useChange } from "../../api/queries";
import { Button } from "../../components/Button";
import { useDialogs } from "../../components/dialogs";
import { notify } from "../../components/Notices";
import { Page } from "../../components/Page";
import { Section } from "../../components/Section";
import { BODY_ROW, CELL, HEAD, HEAD_AMOUNT, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDateTime } from "../../lib/format";
import { formatMoney, formatNumber, isZero } from "../../lib/money";
import { RestoreDialog } from "../backup/RestoreDialog";
import { number } from "../imports/parts";
import { Notes, Review } from "./Review";

const WRONG = "bg-amber-50";

function Accounts({ accounts }: Pick<QuickenReport, "accounts">) {
  return (
    <table className={TABLE} aria-label="Balances">
      <thead>
        <tr>
          <th className={HEAD}>Account</th>
          <th className={cn(HEAD, "w-24")}>Currency</th>
          <th className={cn(HEAD_AMOUNT, "w-32")}>Imported</th>
          <th className={cn(HEAD_AMOUNT, "w-36")}>In Quicken</th>
          <th className={cn(HEAD_AMOUNT, "w-36")}>Here</th>
          <th className={cn(HEAD_AMOUNT, "w-32")}>Difference</th>
          <th className={cn(HEAD, "w-[28%]")}>Why</th>
        </tr>
      </thead>
      <tbody>
        {accounts.map((one) => (
          <tr key={one.quicken_name} className={cn(BODY_ROW, one.reasons.length > 0 && WRONG)}>
            <td className={CELL}>
              <Link to={`/accounts/${one.account_id}`} className="text-accent hover:underline">
                <bdi>{one.name}</bdi>
              </Link>
              {one.name !== one.quicken_name && (
                <span className="block text-slate-500">In Quicken: <bdi>{one.quicken_name}</bdi></span>
              )}
            </td>
            <td className={CELL}>{one.currency_code}</td>
            <td className={cn(CELL, NUMBER)}>
              {one.imported.toLocaleString("en")} of {one.records.toLocaleString("en")}
            </td>
            <td className={cn(CELL, NUMBER)}>
              {one.quicken_balance === null ? <span className="text-slate-500">Not in the files</span> : formatMoney(one.quicken_balance)}
            </td>
            <td className={cn(CELL, NUMBER)}>{formatMoney(one.balance)}</td>
            <td className={cn(CELL, NUMBER)}>
              {one.difference !== null && (isZero(one.difference) ? "None" : formatMoney(one.difference))}
            </td>
            <td className={CELL}>{one.reasons.join(". ")}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Holdings({ holdings }: Pick<QuickenReport, "holdings">) {
  return (
    <table className={TABLE} aria-label="Shares">
      <thead>
        <tr>
          <th className={cn(HEAD, "w-[24%]")}>Account</th>
          <th className={HEAD}>Security</th>
          <th className={cn(HEAD_AMOUNT, "w-36")}>In Quicken</th>
          <th className={cn(HEAD_AMOUNT, "w-36")}>Here</th>
          <th className={cn(HEAD_AMOUNT, "w-40")}>Cost here</th>
        </tr>
      </thead>
      <tbody>
        {holdings.map((one) => (
          <tr key={`${one.account_id} ${one.security}`} className={cn(BODY_ROW, !one.is_same && WRONG)}>
            <td className={CELL}><bdi>{one.account}</bdi></td>
            <td className={CELL}><bdi>{one.security}</bdi></td>
            <td className={cn(CELL, NUMBER)}>{formatNumber(one.quicken_quantity)}</td>
            <td className={cn(CELL, NUMBER)}>{formatNumber(one.quantity)}</td>
            <td className={cn(CELL, NUMBER)}>{formatMoney(one.cost, one.currency_code)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Years({ years }: Pick<QuickenReport, "years">) {
  return (
    <table className={TABLE} aria-label="Income and expenses">
      <thead>
        <tr>
          <th className={HEAD}>Year</th>
          <th className={cn(HEAD, "w-24")}>Currency</th>
          <th className={HEAD_AMOUNT}>Income in Quicken</th>
          <th className={HEAD_AMOUNT}>Income here</th>
          <th className={HEAD_AMOUNT}>Expenses in Quicken</th>
          <th className={HEAD_AMOUNT}>Expenses here</th>
        </tr>
      </thead>
      <tbody>
        {years.map((one) => (
          <tr key={`${one.year} ${one.currency_code}`} className={cn(BODY_ROW, !one.is_same && WRONG)}>
            <td className={cn(CELL, "tabular-nums")}>{one.year}</td>
            <td className={CELL}>{one.currency_code}</td>
            <td className={cn(CELL, NUMBER)}>{formatMoney(one.quicken_income)}</td>
            <td className={cn(CELL, NUMBER)}>{formatMoney(one.income)}</td>
            <td className={cn(CELL, NUMBER)}>{formatMoney(one.quicken_expenses)}</td>
            <td className={cn(CELL, NUMBER)}>{formatMoney(one.expenses)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Counts({ counts }: Pick<QuickenReport, "counts">) {
  const lines: [string, string][] = [
    ["Records in the files", counts.records.toLocaleString("en")],
    ["Entries created", counts.entries.toLocaleString("en")],
    ["Transfers found in both accounts", counts.transfers.toLocaleString("en")],
    ["Transfers found in one account", counts.one_sided.toLocaleString("en")],
    ["Already here from an earlier import", counts.known.toLocaleString("en")],
    ["Left out", counts.left_out.toLocaleString("en")],
    ["Not possible to import", counts.problems.toLocaleString("en")],
    ["Marked as reconciled", counts.reconciled.toLocaleString("en")],
    ["Marked as cleared", counts.cleared.toLocaleString("en")],
    ["New", [
      number(counts.accounts, "account", "accounts"), number(counts.categories, "category", "categories"),
      number(counts.payees, "payee", "payees"), number(counts.securities, "security", "securities"), number(counts.quotes, "price", "prices"),
    ].join(", ")],
  ];
  return (
    <dl className="grid w-fit grid-cols-[max-content_1fr] gap-x-6 gap-y-1">
      {lines.map(([name, text]) => (
        <div key={name} className="contents">
          <dt className="text-slate-600">{name}</dt>
          <dd className="tabular-nums">{text}</dd>
        </div>
      ))}
    </dl>
  );
}

function Verdict({ isGood, children }: { isGood: boolean; children: ReactNode }) {
  const Icon = isGood ? CircleCheck : TriangleAlert;
  return (
    <p
      className={cn(
        "mb-6 flex max-w-4xl items-start gap-2 rounded-md border px-3 py-2",
        isGood ? "border-emerald-300 bg-emerald-50" : "border-amber-300 bg-amber-50",
      )}
    >
      <Icon aria-hidden="true" className={cn("mt-0.5 size-4 shrink-0", isGood ? "text-emerald-700" : "text-amber-700")} />
      <span>{children}</span>
    </p>
  );
}

/** Compares the result of an import with what the files said at that moment. */
export function QuickenReportPage() {
  const { id } = useParams();
  const { data: { created_at, report } } = useSuspenseQuery(quickenImportQuery(Number.parseInt(id ?? "", 10) || 0));
  const dialogs = useDialogs();
  const check = useChange(checkBackup);
  const { accounts, holdings, years, review, notes, counts } = report;
  const differences = [
    [accounts.filter(({ reasons, quicken_balance }) => reasons.length > 0 && quicken_balance !== null).length, "balance", "balances"],
    [holdings.filter(({ is_same }) => !is_same).length, "holding", "holdings"],
    [years.filter(({ is_same }) => !is_same).length, "year of income and expenses", "years of income and expenses"],
  ] as const;
  const wrong = differences.filter(([count]) => count > 0).map(([count, one, several]) => number(count, one, several));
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
      <p className="mb-3 text-slate-600">
        {formatDateTime(created_at)}, from <bdi>{report.files.join(", ")}</bdi>. This is the state right after the import.
      </p>
      <Verdict isGood={wrong.length === 0 && review.length === 0}>
        {wrong.length === 0
          ? "All balances, holdings, income and expenses are the same as in the files."
          : `Different from the files: ${wrong.join(", ")}. The tables say why, as far as it is known.`}
        {review.length > 0 && ` ${number(review.length, "record needs", "records need")} your attention.`}
        {" "}Compare the balances with Quicken itself too, before you stop using it.
      </Verdict>
      <Section title="Balances" isWide>
        <Accounts accounts={accounts} />
      </Section>
      {holdings.length > 0 && (
        <Section title="Shares" isWide>
          <Holdings holdings={holdings} />
        </Section>
      )}
      {years.length > 0 && (
        <Section title="Income and expenses" isWide>
          <p className="mb-2 text-slate-600">Entries with a category, and dividends. Gains from sales are not in the files of Quicken.</p>
          <Years years={years} />
        </Section>
      )}
      {review.length > 0 && (
        <Section title={`To look at (${review.length.toLocaleString("en")})`} isWide>
          <Review items={review} />
        </Section>
      )}
      <Section title="Counted">
        <Counts counts={counts} />
      </Section>
      {notes.length > 0 && (
        <Section title="Good to know">
          <Notes notes={notes} />
        </Section>
      )}
      <Section title="Undo this import">
        <p className="mb-2 text-slate-600">
          The backup from just before the import brings everything back as it was. Whatever you have entered since then is
          lost too, and you see how much that is before anything is replaced.
        </p>
        <bdi dir="ltr" className="mb-3 block break-all text-slate-500">{report.backup}</bdi>
        <Button
          isBusy={check.isPending}
          onClick={() => {
            check.start(report.backup, {
              onSuccess: (preview) => { dialogs.open(<RestoreDialog preview={preview} />); },
              onError: notify,
            });
          }}
        >
          <ArchiveRestore aria-hidden="true" />
          {check.isPending ? "Checking the backup ..." : "Go back to before the import ..."}
        </Button>
      </Section>
    </Page>
  );
}
