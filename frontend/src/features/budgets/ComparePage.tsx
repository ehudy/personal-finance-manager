import { useSuspenseQueries, useSuspenseQuery } from "@tanstack/react-query";
import { CornerDownRight } from "lucide-react";
import type { BudgetState } from "../../api/client";
import { budgetQuery, categoriesQuery } from "../../api/queries";
import { Money } from "../../components/Money";
import { BODY_ROW, CELL, HEAD, HEAD_AMOUNT, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { add, negate } from "../../lib/money";
import { Sum } from "../reports/LinesDialog";
import { Frame, usePlace, YearChoice } from "./Frame";
import { ALL_EXPENSES, inOrder, spentIn, wholeYear } from "./lines";

const GROUP = "border-l border-slate-200";
const plannedFor = ({ lines }: BudgetState, category: number | null) =>
  lines.find(({ category_id }) => category_id === category)?.planned ?? null;
const spentOn = ({ spending }: BudgetState, category: number) =>
  spending.find(({ category_id }) => category_id === category)?.total ?? "0.00";

/** Two years beside each other: what was planned, and what was spent. */
export function ComparePage() {
  const { year, other, search, go } = usePlace();
  const [{ data: later }, { data: earlier }] = useSuspenseQueries({ queries: [budgetQuery(year), budgetQuery(other)] });
  const { data: categories } = useSuspenseQuery(categoriesQuery);
  const currency = later.base_currency;
  const used = new Set(
    [earlier, later].flatMap(({ lines, spending }) => [...lines, ...spending].flatMap(({ category_id }) => category_id ?? [])),
  );
  const rows = inOrder([...used].map((category_id) => ({ category_id })), categories);
  const years = [earlier, later];
  const planned = (state: BudgetState, category: number | null) => {
    const amount = plannedFor(state, category);
    return amount === null ? <span className="text-slate-500">none</span> : <Money amount={amount} currency={currency} />;
  };
  return (
    <Frame
      title="Compare budgets"
      search={search}
      actions={
        <>
          <YearChoice label="Compare" year={other} onChange={(chosen) => { go({ other: chosen }); }} />
          <span className="text-slate-600">with</span>
          <YearChoice label="Year" year={year} onChange={(chosen) => { go({ year: chosen, other }); }} />
        </>
      }
    >
      {rows.length === 0 ? (
        <p className="text-slate-600">There are neither budgets nor expenses in these years.</p>
      ) : (
        <table className={TABLE} aria-label={`${other} and ${year}`}>
          <thead>
            <tr>
              <th className={HEAD}>Category</th>
              {years.map(({ year: one }) => [
                <th key={`${one} planned`} className={cn(HEAD_AMOUNT, GROUP)}>Planned {one}</th>,
                <th key={`${one} spent`} className={HEAD_AMOUNT}>Spent {one}</th>,
              ])}
              <th className={cn(HEAD_AMOUNT, GROUP, "w-40")}>Spent more or less</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ thing: { category_id }, name, isPart }) => (
              <tr key={category_id} className={BODY_ROW}>
                <td className={CELL}>
                  <span className="flex items-start gap-1">
                    {isPart && <CornerDownRight aria-hidden="true" className="mt-0.5 ml-2 size-3.5 shrink-0 text-slate-400" />}
                    <bdi className="min-w-0 break-words">{name}</bdi>
                  </span>
                </td>
                {years.map((state) => [
                  <td key={`${state.year} planned`} className={cn(CELL, NUMBER, GROUP)}>{planned(state, category_id)}</td>,
                  <td key={`${state.year} spent`} className={cn(CELL, NUMBER)}>
                    <Sum
                      amount={spentOn(state, category_id)} currency={currency} title={`${name}, ${state.year}`}
                      wanted={spentIn(category_id, wholeYear(state.year))}
                    />
                  </td>,
                ])}
                <td className={cn(CELL, NUMBER, GROUP)}>
                  <Difference from={spentOn(earlier, category_id)} to={spentOn(later, category_id)} currency={currency} />
                </td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t border-slate-300 font-semibold">
              <td className={CELL}>{ALL_EXPENSES}</td>
              {years.map((state) => [
                <td key={`${state.year} planned`} className={cn(CELL, NUMBER, GROUP)}>{planned(state, null)}</td>,
                <td key={`${state.year} spent`} className={cn(CELL, NUMBER)}><Money amount={state.total} currency={currency} /></td>,
              ])}
              <td className={cn(CELL, NUMBER, GROUP)}>
                <Difference from={earlier.total} to={later.total} currency={currency} />
              </td>
            </tr>
          </tfoot>
        </table>
      )}
      <p className="mt-3 max-w-4xl text-sm text-slate-600">
        Each main category contains its subcategories. The total counts every expense once.
        {earlier.missing + later.missing > 0 && ` ${earlier.missing + later.missing} expenses without an exchange rate are missing in these numbers.`}
      </p>
    </Frame>
  );
}

/** More expenses are not good, so they are not shown in the color of a gain. */
function Difference({ from, to, currency }: { from: string; to: string; currency: string }) {
  const amount = add([to, negate(from)]);
  return (
    <span>
      {!amount.startsWith("-") && amount !== "0.00" && "+"}
      <Money amount={amount} currency={currency} className="text-inherit" />
    </span>
  );
}
