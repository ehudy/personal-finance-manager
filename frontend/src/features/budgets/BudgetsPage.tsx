import { useSuspenseQuery } from "@tanstack/react-query";
import { BellRing, CalendarRange, Copy, CornerDownRight, Pencil, Plus, Trash2, TriangleAlert } from "lucide-react";
import { type BudgetState, type Category, deleteBudget, deleteBudgetLine } from "../../api/client";
import { budgetQuery, budgetsQuery, categoriesQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { DeleteDialog } from "../../components/DeleteDialog";
import { useDialogs } from "../../components/dialogs";
import { SELECT } from "../../components/inputs";
import { Menu } from "../../components/Menu";
import { Money } from "../../components/Money";
import { Section } from "../../components/Section";
import { BODY_ROW, CELL, CELL_MENU, HEAD, HEAD_AMOUNT, HEAD_MENU, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { MONTHS } from "../../lib/dates";
import { formatMoney, isZero } from "../../lib/money";
import { Sum } from "../reports/LinesDialog";
import { AlertDialog, BudgetLineDialog, CopyDialog, PeriodsDialog } from "./BudgetDialogs";
import { Frame, usePlace, YearChoice } from "./Frame";
import { inOrder, largest, monthOf, nameOfPeriod, periodAt, plannedParts, spentIn, sumOf, wholeYear } from "./lines";
import { Used } from "./Used";

const YEAR = "border-l border-slate-200";
const AMOUNT = cn(HEAD_AMOUNT, "w-32"); // seven columns have to fit

interface Parts {
  state: BudgetState;
  month: number;
  categories: readonly Category[];
}

function Lines({ state, month, categories }: Parts) {
  const dialogs = useDialogs();
  const { year, base_currency: currency, lines } = state;
  const whole = largest(lines, categories);
  return (
    <table className={TABLE} aria-label={`Budgets in ${MONTHS[month - 1]} ${year}`}>
      <thead>
        <tr>
          <th className={HEAD}>Category</th>
          <th className={AMOUNT}>Available</th>
          <th className={AMOUNT}>Spent</th>
          <th className={AMOUNT}>Remaining</th>
          <th className={cn(HEAD, "w-40")}>Used</th>
          <th className={cn(AMOUNT, YEAR, "max-md:hidden")}>Planned {year}</th>
          <th className={cn(AMOUNT, "max-md:hidden")}>Spent {year}</th>
          <th className={HEAD_MENU}>
            <span className="sr-only">Actions</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {inOrder(lines, categories).map(({ thing: line, name, isPart }) => {
          const period = periodAt(line, month);
          if (!period) return null;
          const time = nameOfPeriod(line.unit, period);
          return (
            <tr key={line.id} className={cn(BODY_ROW, line.category_id === null && "bg-slate-50 font-medium")}>
              <td className={CELL}>
                <span className="flex items-start gap-1">
                  {isPart && <CornerDownRight aria-hidden="true" className="mt-0.5 ml-2 size-3.5 shrink-0 text-slate-400" />}
                  <button
                    type="button"
                    className="min-w-0 rounded text-left break-words hover:underline"
                    title="Show all periods"
                    onClick={() => { dialogs.open(<PeriodsDialog state={state} line={line} name={name} />); }}
                  >
                    <bdi>{name}</bdi>
                  </button>
                  {line.unit !== "month" && <span className="ml-1 shrink-0 font-normal text-slate-500">{time}</span>}
                  {line.is_exceeded && (
                    <span title="The budgets below it are more than this one.">
                      <TriangleAlert role="img" aria-label="The budgets below it are more than this one." className="mt-0.5 size-4 text-amber-700" />
                    </span>
                  )}
                </span>
              </td>
              <td className={cn(CELL, NUMBER)}>
                <Money amount={sumOf([period.planned, period.carried], (amount) => amount)} currency={currency} />
                {!isZero(period.carried) && (
                  <span className="block text-slate-500" title="Left over from before">incl. {formatMoney(period.carried, currency)}</span>
                )}
              </td>
              <td className={cn(CELL, NUMBER)}>
                <Sum amount={period.actual} currency={currency} title={`${name}, ${time}`} wanted={spentIn(line.category_id, period)} />
              </td>
              <td className={cn(CELL, NUMBER)}>
                <Money amount={period.remaining} currency={currency} />
              </td>
              <td className={CELL}>
                <Used period={period} />
              </td>
              <td className={cn(CELL, NUMBER, YEAR, "max-md:hidden")}>
                <Money amount={line.planned} currency={currency} />
              </td>
              <td className={cn(CELL, NUMBER, "max-md:hidden")}>
                <Sum amount={line.actual} currency={currency} title={`${name}, ${year}`} wanted={spentIn(line.category_id, wholeYear(year))} />
              </td>
              <td className={CELL_MENU}>
                <Menu
                  label={`Actions for ${name}`}
                  items={[
                    { label: "Change ...", icon: Pencil, onSelect: () => { dialogs.open(<BudgetLineDialog state={state} line={line} />); } },
                    { label: "All periods", icon: CalendarRange, onSelect: () => { dialogs.open(<PeriodsDialog state={state} line={line} name={name} />); } },
                    {
                      label: "Delete ...", icon: Trash2, danger: true,
                      onSelect: () => {
                        dialogs.open(
                          <DeleteDialog what="budget" name={`${name}, ${year}`} send={() => deleteBudgetLine(line)}>
                            <p className="mt-2">No entry is changed by this.</p>
                          </DeleteDialog>,
                        );
                      },
                    },
                  ]}
                />
              </td>
            </tr>
          );
        })}
      </tbody>
      {whole.length > 1 && (
        <tfoot>
          <tr className="border-t border-slate-300 font-semibold">
            <td className={CELL} colSpan={5}>
              All categories with a budget
            </td>
            <td className={cn(CELL, NUMBER, YEAR, "max-md:hidden")}>
              <Money amount={sumOf(whole, ({ planned }) => planned)} currency={currency} />
            </td>
            <td className={cn(CELL, NUMBER, "max-md:hidden")}>
              <Money amount={sumOf(whole, ({ actual }) => actual)} currency={currency} />
            </td>
            <td />
          </tr>
        </tfoot>
      )}
    </table>
  );
}

/** Where money went without a plan. */
function Unplanned({ state, month, categories }: Parts) {
  const dialogs = useDialogs();
  const { year, base_currency: currency, unplanned } = state;
  return (
    <table className={TABLE} aria-label="Expenses without a budget">
      <thead>
        <tr>
          <th className={HEAD}>Category</th>
          <th className={cn(HEAD_AMOUNT, "w-44")}>{MONTHS[month - 1]}</th>
          <th className={cn(HEAD_AMOUNT, "w-44")}>{year}</th>
          <th className={cn(HEAD, "w-32")}>
            <span className="sr-only">Actions</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {inOrder(unplanned, categories).map(({ thing: { category_id, months, total }, name }) => {
          const without = plannedParts(state, category_id, categories);
          const label = without.length > 0 ? `${name}, the rest` : name;
          return (
            <tr key={category_id} className={BODY_ROW}>
              <td className={CELL}>
                <bdi>{label}</bdi>
              </td>
              <td className={cn(CELL, NUMBER)}>
                <Sum
                  amount={months[month - 1] ?? "0.00"} currency={currency} title={`${label}, ${MONTHS[month - 1]} ${year}`}
                  wanted={spentIn(category_id, monthOf(year, month), without)}
                />
              </td>
              <td className={cn(CELL, NUMBER)}>
                <Sum amount={total} currency={currency} title={`${label}, ${year}`} wanted={spentIn(category_id, wholeYear(year), without)} />
              </td>
              <td className="px-2 py-0.5 text-right">
                <Button
                  size="small"
                  aria-label={`Plan ${name}`}
                  onClick={() => { dialogs.open(<BudgetLineDialog state={state} category={category_id} />); }}
                >
                  Plan ...
                </Button>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** What the user wants to spend, and what was spent. */
export function BudgetsPage() {
  const { year, month, search, go } = usePlace();
  const { data: state } = useSuspenseQuery(budgetQuery(year));
  const { data: budgets } = useSuspenseQuery(budgetsQuery);
  const { data: categories } = useSuspenseQuery(categoriesQuery);
  const dialogs = useDialogs();
  const { currency_code, base_currency, lines, unplanned, version, missing } = state;
  const isUsable = currency_code === null || currency_code === base_currency;
  const canCopy = isUsable && budgets.some((one) => one.year !== year && one.lines > 0 && one.currency_code === base_currency);
  const create = () => { dialogs.open(<BudgetLineDialog state={state} />); };
  const copy = () => { dialogs.open(<CopyDialog year={year} />); };
  return (
    <Frame
      title="Budgets"
      search={search}
      actions={
        <>
          <YearChoice label="Year" year={year} onChange={(chosen) => { go({ year: chosen }); }} />
          <select
            aria-label="Month"
            className={cn(SELECT, "w-auto")}
            value={month}
            onChange={(event) => { go({ month: Number.parseInt(event.target.value, 10) }); }}
          >
            {MONTHS.map((name, index) => (
              <option key={name} value={index + 1}>
                {name}
              </option>
            ))}
          </select>
          {version !== null && (
            <Menu
              label={`Actions for the budget of ${year}`}
              items={[
                ...(canCopy ? [{ label: "Copy from another year ...", icon: Copy, onSelect: copy }] : []),
                { label: "Warnings ...", icon: BellRing, onSelect: () => { dialogs.open(<AlertDialog state={state} />); } },
                {
                  label: `Delete the budget of ${year} ...`, icon: Trash2, danger: true,
                  onSelect: () => {
                    dialogs.open(
                      <DeleteDialog what="budget" name={`The whole budget of ${year}`} send={() => deleteBudget(year, version)}>
                        <p className="mt-2">No entry is changed by this.</p>
                      </DeleteDialog>,
                    );
                  },
                },
              ]}
            />
          )}
          {isUsable && (
            <Button look="primary" onClick={create}>
              <Plus aria-hidden="true" />
              New budget
            </Button>
          )}
        </>
      }
    >
      {missing > 0 && (
        <p className="mb-3 max-w-4xl rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          {missing === 1 ? "One expense" : `${missing} expenses`} of {year} {missing === 1 ? "has" : "have"} no exchange rate and{" "}
          {missing === 1 ? "is" : "are"} missing in these numbers.
        </p>
      )}
      {!isUsable && (
        <p className="mb-3 max-w-4xl rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          This budget is in {currency_code}, but your base currency is {base_currency} now, so they cannot be compared. Change the
          base currency back in the settings, or delete this budget and make a new one.
        </p>
      )}
      {isUsable && lines.length === 0 && (
        <Section title={`No budget for ${year}`}>
          <p className="text-slate-600">
            Plan how much you want to spend on a category, or on everything together. The application compares this with your
            entries and warns you before it is used up.
          </p>
          {canCopy && (
            <Button className="mt-3" onClick={copy}>
              <Copy aria-hidden="true" />
              Copy from another year ...
            </Button>
          )}
        </Section>
      )}
      {lines.length > 0 && (
        <div className="mb-8">
          <Lines state={state} month={month} categories={categories} />
        </div>
      )}
      {unplanned.length > 0 && (
        <Section title="Expenses without a budget">
          <Unplanned state={state} month={month} categories={categories} />
        </Section>
      )}
    </Frame>
  );
}
