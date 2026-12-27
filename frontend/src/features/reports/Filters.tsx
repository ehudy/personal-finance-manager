import { useSuspenseQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { ReportName } from "../../api/client";
import { accountsQuery, accountTypesQuery, categoriesQuery, preferencesQuery } from "../../api/queries";
import { ChooseMany, type Group } from "../../components/ChooseMany";
import { DateInput } from "../../components/DateInput";
import { SearchField } from "../../components/fields";
import { SELECT } from "../../components/inputs";
import { cn } from "../../lib/cn";
import { formatDay, readDay, today } from "../../lib/dates";
import { byName } from "../../lib/sort";
import { YearChoice } from "../budgets/Frame";
import { type Choices, comparisonsOf, PERIODS } from "./choices";

function Choose({ label, value, options, onChange }: {
  label: string; value: string; options: readonly { value: string; label: string }[]; onChange: (value: string) => void;
}) {
  return (
    <select aria-label={label} className={cn(SELECT, "w-auto max-w-72")} value={value} onChange={(event) => { onChange(event.target.value); }}>
      {options.map((one) => (
        <option key={one.value} value={one.value}>{one.label}</option>
      ))}
    </select>
  );
}

/** A date counts as soon as it is complete. Until then, the report stays as it is. */
function Day({ label, day, onChange }: { label: string; day: string; onChange: (day: string) => void }) {
  const [typed, setTyped] = useState({ text: formatDay(day), day });
  if (typed.day !== day) setTyped({ text: formatDay(day), day });
  return (
    <DateInput
      aria-label={label}
      className="w-28"
      value={typed.text}
      onChange={(text) => {
        const read = /^\d\d?[/.-]\d\d?[/.-]\d{4}$/.test(text) ? readDay(text) : null;
        setTyped({ text, day: read ?? day });
        if (read !== null && read !== day) onChange(read);
      }}
    />
  );
}

/** Which accounts, by their types, and which categories can be chosen. */
function useGroups(report: ReportName) {
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const { data: types } = useSuspenseQuery(accountTypesQuery);
  const { data: categories } = useSuspenseQuery(categoriesQuery);
  const ofInvestments = report.name === "investments" || report.name === "gains";
  const kinds = report.name === "expenses" ? ["expense"] as const : report.name === "income" ? ["income"] as const : ["expense", "income"] as const;
  return {
    accounts: types
      .filter(({ behavior }) => !ofInvestments || behavior === "investment")
      .map(({ id, name }): Group => ({ name, options: accounts.filter(({ account_type_id }) => account_type_id === id).sort(byName) })),
    categories: kinds.map((kind): Group => ({
      name: kind === "expense" ? "Expenses" : "Income",
      options: categories.filter((one) => one.kind === kind && one.parent_id === null).sort(byName).flatMap((main) => [
        main, ...categories.filter(({ parent_id }) => parent_id === main.id).sort(byName).map((part) => ({ ...part, isPart: true })),
      ]),
    })),
    currencies: [...new Set(accounts.map(({ currency_code }) => currency_code))].sort(),
  };
}

/** One row above the report. The dates come first, and only what this report follows is there. */
export function Filters({ report, choices: { period, wish, choose, search, setSearch } }: { report: ReportName; choices: Choices }) {
  const { accounts, categories, currencies } = useGroups(report);
  const { data: { base_currency } } = useSuspenseQuery(preferencesQuery);
  const follows = (choice: ReportName["follows"][number]) => report.follows.includes(choice);
  const dates = (changes: { from?: string; to?: string }) => {
    const usual = { from: wish.date_from ?? wish.date_to, to: wish.date_to };
    choose({ period: "custom", ...usual, ...changes });
  };
  if (report.name === "budget") {
    const year = Number.parseInt(wish.date_to, 10);
    const now = today().slice(0, 4);
    return (
      <YearChoice
        label="Year" year={year}
        onChange={(chosen) => { choose(String(chosen) === now ? { period: "year" } : { period: "custom", from: `${chosen}-01-01`, to: `${chosen}-12-31` }); }}
      />
    );
  }
  return (
    <>
      {follows("date_from") ? (
        <>
          <Choose
            label="Period" value={period} options={PERIODS}
            onChange={(value) => { if (value === "custom") dates({}); else choose({ period: value, from: null, to: null }); }}
          />
          {period === "custom" && (
            <span className="flex items-center gap-1.5">
              <Day label="First day" day={wish.date_from ?? wish.date_to} onChange={(from) => { dates({ from }); }} />
              to
              <Day label="Last day" day={wish.date_to} onChange={(to) => { dates({ to }); }} />
            </span>
          )}
        </>
      ) : (
        <span className="flex items-center gap-1.5">
          On
          <Day label="Day" day={wish.date_to} onChange={(to) => { dates(wish.date_from != null && wish.date_from > to ? { from: to, to } : { to }); }} />
        </span>
      )}
      {follows("step") && (
        <Choose
          label="Each row is" value={wish.step ?? ""} onChange={(step) => { choose({ step }); }}
          options={[
            { value: "", label: "Automatic steps" }, { value: "month", label: "By month" }, { value: "quarter", label: "By quarter" },
            { value: "year", label: "By year" },
          ]}
        />
      )}
      {follows("accounts") && (
        <ChooseMany
          label="Accounts" all={report.name === "cash-flow" ? "Cash accounts" : "All accounts"} several="accounts" groups={accounts}
          chosen={wish.accounts ?? null} onChange={(chosen) => { choose({ accounts: chosen?.join(",") ?? null }); }}
        />
      )}
      {follows("categories") && (
        <ChooseMany
          label="Categories" all="All categories" several="categories" groups={categories}
          chosen={wish.categories ?? null} onChange={(chosen) => { choose({ categories: chosen?.join(",") ?? null }); }}
        />
      )}
      {follows("currency") && currencies.length > 1 && (
        <Choose
          label="Currency" value={wish.currency ?? ""} onChange={(currency) => { choose({ currency }); }}
          options={[
            { value: "", label: `All in ${base_currency}` }, ...currencies.map((code) => ({ value: code, label: `Only ${code}` })),
          ]}
        />
      )}
      {follows("compare") && (
        <Choose
          label="Compare with" value={wish.compare ?? ""} onChange={(compare) => { choose({ compare }); }}
          options={comparisonsOf(period)}
        />
      )}
      {follows("compare") && wish.compare === "custom" && (
        <span className="flex items-center gap-1.5">
          <Day
            label="First day of the other time" day={wish.compare_from ?? wish.date_to}
            onChange={(from) => { choose({ "other-from": from, "other-to": wish.compare_to ?? null }); }}
          />
          to
          <Day
            label="Last day of the other time" day={wish.compare_to ?? wish.date_to}
            onChange={(to) => { choose({ "other-from": wish.compare_from ?? null, "other-to": to }); }}
          />
        </span>
      )}
      {follows("search") && <SearchField label="Search a payee" value={search} onChange={setSearch} />}
    </>
  );
}
