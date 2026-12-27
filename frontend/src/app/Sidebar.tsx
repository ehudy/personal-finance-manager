import { useSuspenseQuery } from "@tanstack/react-query";
import { ArrowLeftRight, ChartCandlestick, ChartColumn, ChartPie, CircleQuestionMark, DatabaseBackup, FileInput, Landmark, LayoutDashboard, ListChecks, type LucideIcon, Pencil, Repeat, Settings, Store, Tags, Trash2, Wallet } from "lucide-react";
import type { ReactNode } from "react";
import { NavLink } from "react-router";
import type { Account } from "../api/client";
import { statusQuery } from "../api/queries";
import { Estimate } from "../components/Estimate";
import { Money } from "../components/Money";
import { BaseTotal } from "../features/accounts/BaseTotal";
import { useAccounts, worthOf } from "../features/accounts/groups";
import { doubtAbout } from "../features/accounts/values";
import { useUnsavedAccounts } from "../features/register/Unsaved";
import { cn } from "../lib/cn";
import { isZero } from "../lib/money";
import { byName } from "../lib/sort";

const AREAS: readonly { to: string; name: string; icon: LucideIcon }[] = [
  { to: "/dashboard", name: "Dashboard", icon: LayoutDashboard },
  { to: "/accounts", name: "Accounts", icon: Landmark },
  { to: "/transactions", name: "Transactions", icon: ArrowLeftRight },
  { to: "/investments", name: "Investments", icon: ChartCandlestick },
  { to: "/reconciliation", name: "Reconciliation", icon: ListChecks },
  { to: "/recurring", name: "Recurring transactions", icon: Repeat },
  { to: "/budgets", name: "Budgets", icon: ChartPie },
  { to: "/reports", name: "Reports", icon: ChartColumn },
  { to: "/categories", name: "Categories", icon: Tags },
  { to: "/payees", name: "Payees", icon: Store },
  { to: "/import", name: "Import / Export", icon: FileInput },
  { to: "/backup", name: "Backup / Restore", icon: DatabaseBackup },
  { to: "/recycle-bin", name: "Recycle Bin", icon: Trash2 },
  { to: "/settings", name: "Settings", icon: Settings },
  { to: "/help", name: "Help", icon: CircleQuestionMark },
];
/** These have pages below them, which belong to the same area. */
const WITH_PAGES: readonly string[] = ["/investments", "/reconciliation", "/budgets", "/reports", "/import", "/help"];
const LINK =
  "flex items-center gap-2.5 rounded-md px-2.5 text-slate-700 hover:bg-slate-200/60 " +
  "aria-[current=page]:bg-accent-soft aria-[current=page]:font-medium aria-[current=page]:text-accent-dark " +
  "aria-[current=page]:shadow-[inset_3px_0_0_var(--color-accent)]";

function Section({ name, total, children }: { name: string; total?: ReactNode; children?: ReactNode }) {
  return (
    <section className="mt-3">
      <h3 className="flex items-start justify-between gap-2 border-b border-slate-200 px-2.5 pb-1 text-sm font-semibold text-slate-600">
        <bdi className="min-w-0 truncate">{name}</bdi>
        <span className="text-right">{total}</span>
      </h3>
      <ul className="mt-0.5">{children}</ul>
    </section>
  );
}

function AccountLink({ account }: { account: Account }) {
  const isUnsaved = useUnsavedAccounts().has(account.id);
  const worth = worthOf(account);
  const doubt = doubtAbout(account);
  return (
    <li>
      <NavLink
        to={`/accounts/${account.id}`}
        title={account.name}
        className={cn(LINK, "justify-between py-0.5")}
      >
        <bdi className={cn("min-w-0 truncate", account.is_archived && "italic opacity-80")}>{account.name}</bdi>
        {isUnsaved && <Pencil role="img" aria-label="An entry was not saved" className="size-3.5 shrink-0" />}
        {worth === null ? (
          <span className="ml-auto text-amber-800" title="An exchange rate is missing">no rate</span>
        ) : (
          <span className="ml-auto whitespace-nowrap">
            {doubt !== null && <Estimate why={doubt} />}
            <Money amount={worth} currency={account.currency_code} />
          </span>
        )}
      </NavLink>
    </li>
  );
}

function Accounts() {
  const { all, visible, archived, showArchived, groups, base } = useAccounts();
  const favorites = visible.filter((account) => account.is_favorite).sort(byName);
  const hidden = showArchived ? [] : archived.filter((account) => !isZero(worthOf(account) ?? "1.00"));
  return (
    <>
      {favorites.length > 0 && (
        <Section name="Favorites">
          {favorites.map((account) => (
            <AccountLink key={account.id} account={account} />
          ))}
        </Section>
      )}
      {groups.map(({ type, accounts }) => (
        <Section key={type.id} name={type.name} total={<BaseTotal accounts={accounts} base={base} />}>
          {accounts.map((account) => (
            <AccountLink key={account.id} account={account} />
          ))}
        </Section>
      ))}
      {hidden.length > 0 && <Section name="Archived, hidden" total={<BaseTotal accounts={hidden} base={base} />} />}
      {all.length > 0 && <Section name="Total" total={<BaseTotal accounts={all} base={base} />} />}
    </>
  );
}

/** How much is still to do in an area. */
function Open({ area }: { area: string }) {
  const { data: { backup, recurring, budget_alerts } } = useSuspenseQuery(statusQuery);
  const [count, what] = area === "/backup" ? [backup.new_entries, "not backed up"]
    : area === "/recurring" ? [recurring.waiting, "waiting for approval"]
      : area === "/budgets" ? [budget_alerts, "used up, or nearly"] : [0, ""];
  if (count === 0) return null;
  return (
    <>
      {" "}
      <span className="ml-auto rounded-full bg-slate-200 px-2 text-sm text-slate-800 tabular-nums">
        {count}
        <span className="sr-only"> {what}</span>
      </span>
    </>
  );
}

export function Sidebar({ onNavigate }: { onNavigate: () => void }) {
  return (
    <div
      className="flex min-h-full flex-col p-2 pb-6"
      onClick={(event) => {
        if (event.target instanceof Element && event.target.closest("a")) onNavigate();
      }}
    >
      <p className="flex items-center gap-2.5 px-2 pt-1 pb-3 font-semibold tracking-tight">
        <span className="flex size-6 items-center justify-center rounded-md bg-accent text-white">
          <Wallet aria-hidden="true" className="size-4" />
        </span>
        Personal Finance Manager
      </p>
      <nav aria-label="Areas">
        <ul className="space-y-0.5">
          {AREAS.map(({ to, name, icon: Icon }) => (
            <li key={to}>
              <NavLink to={to} end={!WITH_PAGES.includes(to)} className={cn(LINK, "h-7.5")}>
                <Icon aria-hidden="true" className="size-4 shrink-0 opacity-80" />
                {name}
                <Open area={to} />
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <nav aria-label="Accounts with balances" className="mt-2">
        <Accounts />
      </nav>
    </div>
  );
}
