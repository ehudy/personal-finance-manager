import { useSuspenseQuery } from "@tanstack/react-query";
import { ArrowLeftRight, ChartCandlestick, ChartPie, CircleCheck, Coins, DatabaseBackup, FileInput, ListChecks, type LucideIcon, Plus, Repeat, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import type { Dashboard, Status } from "../../api/client";
import { accountsQuery, dashboardQuery, recurringQuery, statusQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { useDialogs } from "../../components/dialogs";
import { Estimate } from "../../components/Estimate";
import { Money } from "../../components/Money";
import { notify } from "../../components/Notices";
import { Page } from "../../components/Page";
import { BODY_ROW, CELL, NUMBER } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay, today } from "../../lib/dates";
import { formatDate } from "../../lib/format";
import { add, formatMoney, isNegative, isZero } from "../../lib/money";
import { AccountDialog } from "../accounts/AccountDialog";
import { newEntries } from "../backup/names";
import { Reasons } from "../investments/Frame";
import { describeDistance, describeSides, nameOf } from "../recurring/rhythm";
import { EntryDialog } from "../register/EntryDialog";
import { useSidesFor } from "../register/sides";
import { beginNew } from "../register/useEntry";
import { Sum } from "../reports/LinesDialog";
import { ReportChart } from "../reports/ReportChart";

const LIST = "w-full table-fixed border-collapse text-sm";
const LINK = "text-accent hover:underline";
const UPCOMING = 8;

/** A part of the first page. Its title leads to the page with everything about it. */
function Part({ title, to, more, className, children }: { title: string; to: string; more?: string; className?: string; children: ReactNode }) {
  return (
    <section className={cn("min-w-0", className)}>
      <div className="mb-1 flex items-baseline justify-between gap-4 border-b border-slate-200 pb-1">
        <h2 className="font-semibold">{title}</h2>
        <Link to={to} className={cn(LINK, "text-sm")} aria-label={`${title}: ${more ?? "show all"}`}>{more ?? "Show all"}</Link>
      </div>
      {children}
    </section>
  );
}

function Figures({ page }: { page: Dashboard }) {
  const { base_currency: currency, change } = page;
  const isEstimate = (name: Dashboard["estimates"][number]) => page.estimates.includes(name);
  const figures: [string, string, string, boolean][] = [
    ["Assets", page.assets, "/reports/balances", isEstimate("assets")], ["Debts", page.debts, "/reports/balances", false],
    ["Cash", page.cash, "/reports/cash-flow", false], ["Investments", page.investments, "/investments", isEstimate("investments")],
    ["Pension and others", page.long_term, "/reports/allocation", isEstimate("long_term")],
  ];
  return (
    <dl className="mb-5 flex flex-wrap items-start gap-x-9 gap-y-3 rounded-md border border-slate-200 px-4 py-2.5">
      <div>
        <dt className="text-sm text-slate-600">
          <Link to="/reports/net-worth" className="hover:underline">Net worth</Link>
          <span className="ml-3">{isZero(change) ? "no change" : `${isNegative(change) ? "" : "+"}${formatMoney(change, currency)}`} this month</span>
        </dt>
        <dd>{isEstimate("net_worth") && <Estimate />}<Money amount={page.net_worth} currency={currency} className="text-2xl font-semibold" /></dd>
      </div>
      {figures.map(([name, amount, to, isEstimated]) => (
        <div key={name}>
          <dt className="text-sm text-slate-600"><Link to={to} className="hover:underline">{name}</Link></dt>
          <dd className="pt-1">{isEstimated && <Estimate />}<Money amount={amount} currency={currency} className="text-lg font-semibold" /></dd>
        </div>
      ))}
    </dl>
  );
}

interface Task {
  icon: LucideIcon;
  to: string;
  what: ReactNode;
  /** It should not wait. */
  isUrgent?: boolean;
}

const RECONCILIATION = {
  needs_review: "was changed after its reconciliation",
  in_progress: "has a statement that is not finished",
  due: "was not reconciled for a while",
} as const;

function tasksOf({ budgets, reconciliation, base_currency }: Dashboard, { backup, recurring }: Status): Task[] {
  const missing: Task[] = recurring.waiting === 0 ? [] : [{
    icon: Repeat, to: "/recurring", isUrgent: true,
    what: recurring.waiting === 1 ? "One recurring transaction waits for your approval" : `${recurring.waiting} recurring transactions wait for your approval`,
  }];
  return [
    ...missing,
    ...budgets.map(({ name, period }): Task => ({
      icon: ChartPie, to: "/budgets", isUrgent: period.state === "over",
      what: (
        <>
          <bdi>{name}</bdi>: {formatMoney(period.actual, base_currency)} of {formatMoney(add([period.planned, period.carried]), base_currency)} spent
          {period.state === "over" && ", more than planned"}
        </>
      ),
    })),
    ...reconciliation.map(({ account_id, name, reason, last }): Task => ({
      icon: ListChecks, to: `/reconciliation/${account_id}`, isUrgent: reason === "needs_review",
      what: <><bdi>{name}</bdi> {RECONCILIATION[reason]}{last !== null && reason === "due" && `, since ${formatDay(last)}`}</>,
    })),
    ...(backup.new_entries === 0 ? [] : [{
      icon: DatabaseBackup, to: "/backup", isUrgent: backup.is_due,
      what: backup.last ? `${newEntries(backup.new_entries)} since the last backup on ${formatDate(backup.last.created_at)}` : `${newEntries(backup.new_entries)}, and no backup yet`,
    }]),
  ];
}

function Attention({ page }: { page: Dashboard }) {
  const { data: status } = useSuspenseQuery(statusQuery);
  const tasks = tasksOf(page, status);
  return (
    <section className="min-w-0">
      <h2 className="mb-1 border-b border-slate-200 pb-1 font-semibold">Needs your attention</h2>
      {tasks.length === 0 ? (
        <p className="flex items-center gap-2 py-1 text-slate-600">
          <CircleCheck aria-hidden="true" className="size-4 text-green-700" />
          Nothing at the moment.{status.backup.last && ` The last backup was made on ${formatDate(status.backup.last.created_at)}.`}
        </p>
      ) : (
        <ul className="text-sm">
          {tasks.map(({ icon: Icon, to, what, isUrgent = false }, index) => (
            <li key={index} className="border-b border-slate-100">
              <Link to={to} className="flex items-start gap-2 px-1 py-1 hover:bg-accent-soft/60">
                <Icon aria-hidden="true" className={cn("mt-0.5 size-4 shrink-0", isUrgent ? "text-amber-700" : "text-slate-500")} />
                <span className="min-w-0">{what}</span>
                {isUrgent && <TriangleAlert role="img" aria-label="Important" className="mt-0.5 ml-auto size-4 shrink-0 text-amber-700" />}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Upcoming() {
  const { data: { schedules, waiting, upcoming } } = useSuspenseQuery(recurringQuery);
  const sidesFor = useSidesFor();
  const dates = [...waiting, ...upcoming.filter(({ state }) => state !== "skipped")].slice(0, UPCOMING);
  return (
    <Part title="Upcoming transactions" to="/recurring">
      {dates.length === 0 ? (
        <p className="py-1 text-slate-600">No recurring transaction is due soon.</p>
      ) : (
        <table className={LIST} aria-label="Upcoming transactions">
          <tbody>
            {dates.map((one) => {
              const schedule = schedules.find(({ id }) => id === one.schedule_id);
              if (!schedule) return null;
              const sides = sidesFor(schedule.account_id);
              return (
                <tr key={one.key} className={BODY_ROW}>
                  <td className={cn(CELL, "w-26 pl-1 tabular-nums")} title={describeDistance(one.date, today())}>{formatDay(one.date)}</td>
                  <td className={cn(CELL, "truncate")}>
                    <bdi>{nameOf(schedule, sides)}</bdi>
                    {schedule.payee !== null && <bdi className="ml-2 text-slate-500">{describeSides(schedule, sides)}</bdi>}
                  </td>
                  <td className={cn(CELL, NUMBER, "w-32 pr-1")}><Money amount={one.amount} currency={schedule.currency_code} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </Part>
  );
}

/** One color, because it is one thing. The length compares the categories with the largest one. */
function Spending({ page: { spending, base_currency } }: { page: Dashboard }) {
  const cents = (amount: string) => (isNegative(amount) ? 0n : BigInt(amount.replace(".", "")));
  const largest = spending.reduce((most, { amount }) => (cents(amount) > most ? cents(amount) : most), 1n);
  return (
    <Part title="Expenses this month" to="/reports/expenses?period=month" more="Show the report">
      {spending.length === 0 ? (
        <p className="py-1 text-slate-600">There are no expenses in this month yet.</p>
      ) : (
        <table className={LIST} aria-label="Expenses this month">
          <thead className="text-slate-600">
            <tr>
              <th className="px-1 py-1 text-left font-normal"><span className="sr-only">Category</span></th>
              <th className="w-32 px-2 py-1 text-right font-normal">This month</th>
              <th className="w-32 px-1 py-1 text-right font-normal">Last month</th>
            </tr>
          </thead>
          <tbody>
            {spending.map(({ name, amount, before, lines }) => (
              <tr key={name} className={BODY_ROW}>
                <td className={cn(CELL, "pl-1")}>
                  <span className="block truncate"><bdi>{name}</bdi></span>
                  <span aria-hidden="true" className="mt-0.5 block h-1.5 rounded-r-sm bg-[#257de0]" style={{ width: `${(cents(amount) * 100n) / largest}%` }} />
                </td>
                <td className={cn(CELL, NUMBER)}><Sum amount={amount} currency={base_currency} title={`${name}, this month`} wanted={lines} /></td>
                <td className={cn(CELL, NUMBER, "pr-1 text-slate-600")}><Money amount={before} currency={base_currency} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Part>
  );
}

function Recent({ page: { recent } }: { page: Dashboard }) {
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const sidesFor = useSidesFor();
  return (
    <Part title="Recent transactions" to="/transactions">
      {recent.length === 0 ? (
        <p className="py-1 text-slate-600">There are no transactions yet.</p>
      ) : (
        <table className={LIST} aria-label="Recent transactions">
          <tbody>
            {recent.map((row) => {
              const account = accounts.find(({ id }) => id === row.entered_in);
              const [line] = row.lines;
              const side = row.lines.length > 1 ? "Split" : line && account ? sidesFor(account.id).name(line) : "";
              return (
                <tr key={row.id} className={BODY_ROW}>
                  <td className={cn(CELL, "w-26 pl-1 tabular-nums")}>{formatDay(row.date)}</td>
                  <td className={cn(CELL, "truncate")}>
                    {account ? (
                      <Link to={`/accounts/${account.id}`} state={{ transactionId: row.transaction_id }} className={LINK}>
                        <bdi>{row.payee ?? (side || (row.comment ?? account.name))}</bdi>
                      </Link>
                    ) : <bdi>{row.payee ?? row.comment}</bdi>}
                    {row.payee !== null && <bdi className="ml-2 text-slate-500">{side}</bdi>}
                  </td>
                  <td className={cn(CELL, "w-1/4 truncate text-slate-600")}><bdi>{account?.name}</bdi></td>
                  <td className={cn(CELL, NUMBER, "w-32 pr-1")}><Money amount={row.amount} currency={row.currency_code} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </Part>
  );
}

function Shortcuts() {
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const dialogs = useDialogs();
  const usable = accounts.filter(({ is_archived }) => !is_archived);
  const first = usable.find(({ is_favorite }) => is_favorite) ?? usable[0];
  const places: [string, string, LucideIcon][] = [
    ["/transactions", "Transactions", ArrowLeftRight], ["/import/new", "Import a file", FileInput], ["/reconciliation", "Reconcile", ListChecks],
    ["/investments", "Prices", ChartCandlestick], ["/backup", "Backup", DatabaseBackup],
  ];
  return (
    <nav aria-label="Shortcuts" className="flex flex-wrap items-center gap-x-1 gap-y-2">
      {places.map(([to, name, Icon]) => (
        <Link key={to} to={to} className="flex h-8 items-center gap-1.5 rounded-md px-2.5 text-slate-700 hover:bg-slate-100">
          <Icon aria-hidden="true" className="size-4 opacity-80" />
          {name}
        </Link>
      ))}
      {first && (
        <Button
          look="primary" className="ml-2"
          onClick={() => {
            dialogs.open(<EntryDialog initial={beginNew(first.id, today())} onSaved={() => { notify("The transaction was saved."); }} />);
          }}
        >
          <Plus aria-hidden="true" />
          New entry
        </Button>
      )}
    </nav>
  );
}

function Welcome() {
  const dialogs = useDialogs();
  return (
    <div className="max-w-xl text-slate-600">
      <p className="mb-2 text-base font-semibold text-slate-800">Welcome</p>
      <p>
        Begin with your accounts: a bank account, a credit card, a deposit or a pension fund. You need the balance of each
        on the day on which you want to begin. After that, this page shows what you own, what you spend, and what needs your
        attention.
      </p>
      <Button look="primary" className="mt-3" onClick={() => { dialogs.open(<AccountDialog />); }}>
        <Coins aria-hidden="true" />
        New account
      </Button>
    </div>
  );
}

/** The first page: how things are today, and what needs attention. Every number leads to what is behind it. */
export function DashboardPage() {
  const { data: page } = useSuspenseQuery(dashboardQuery);
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  if (accounts.length === 0) return <Page title="Dashboard" help="the-screen"><Welcome /></Page>;
  return (
    <Page title="Dashboard" help="dashboard" actions={<Shortcuts />}>
      <Reasons title="These numbers are not complete" reasons={page.missing} />
      <Figures page={page} />
      <div className="grid items-start gap-x-10 gap-y-6 lg:grid-cols-2">
        <Part title="Net worth" to="/reports/net-worth" more="Show the report"><ReportChart chart={page.worth} height={200} /></Part>
        <Part title="Income and expenses" to="/reports/income-expenses" more="Show the report"><ReportChart chart={page.months} height={176} /></Part>
        <Attention page={page} />
        <Upcoming />
        <Spending page={page} />
        <Recent page={page} />
      </div>
      {page.notes.length > 0 && (
        <ul className="mt-5 max-w-4xl list-disc pl-5 text-sm text-slate-600">
          {page.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
    </Page>
  );
}
