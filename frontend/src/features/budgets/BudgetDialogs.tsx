import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import {
  type BudgetLine, type BudgetLineFields, type BudgetState, changeBudget, changeBudgetLine, copyBudget, createBudgetLine,
} from "../../api/client";
import { budgetQuery, budgetsQuery, categoriesQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { Dialog, DialogBody, DialogButtons } from "../../components/Dialog";
import { useClose } from "../../components/dialogs";
import { AmountField, CheckField, SelectField, TextField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { Money } from "../../components/Money";
import { notify } from "../../components/Notices";
import { BODY_ROW, CELL, HEAD, HEAD_AMOUNT, NUMBER, TABLE } from "../../components/table";
import { useForm } from "../../components/useForm";
import { cn } from "../../lib/cn";
import { MONTHS } from "../../lib/dates";
import { formatMoney, isNegative, isZero, readMoney } from "../../lib/money";
import { allSides } from "../register/sides";
import { ALL_EXPENSES, nameOfPeriod, spentIn, type Unit, UNITS, unitOf } from "./lines";
import { Sum } from "../reports/LinesDialog";
import { Used } from "./Used";

const nameOfField = (unit: Unit, place: number) => (unit === "month" ? (MONTHS[place] ?? "") : `Quarter ${place + 1}`);
/** "amount" is for every period, and "1" to "12" are for single ones. */
const PLACES = Array.from({ length: 12 }, (_, place) => String(place + 1));

/** What the window shows at first. Only text and check marks, so that it can also have the names of the places. */
function typedLine(line: BudgetLine | undefined, category: number | undefined) {
  const planned = line?.periods.map((one) => formatMoney(one.planned)) ?? [];
  const [first = ""] = planned;
  const differs = planned.some((amount) => amount !== first);
  const single: Record<string, string> = Object.fromEntries(PLACES.map((place, index) => [place, planned[index] ?? ""]));
  const unit: Unit = line?.unit ?? "month";
  return {
    ...single,
    category_id: line ? String(line.category_id ?? "all") : String(category ?? ""),
    unit, carry_forward: line?.carry_forward ?? false, differs, amount: differs ? "" : first,
  };
}
type Typed = ReturnType<typeof typedLine>;
const typedAt = (typed: Typed, place: string) => (typed as Readonly<Record<string, string | boolean>>)[place] ?? "";

interface LineDialogProps {
  state: BudgetState;
  line?: BudgetLine;
  /** What a new one is for. */
  category?: number;
}

/** How much may be spent on a category, or on everything together. */
export function BudgetLineDialog({ state: { year, base_currency: currency, lines }, line, category }: LineDialogProps) {
  const close = useClose();
  const { data: categories } = useSuspenseQuery(categoriesQuery);
  const { data: before } = useQuery(budgetQuery(year - 1));
  const sides = allSides(categories, []);
  const form = useForm({
    initial: typedLine(line, category),
    read: (typed) => {
      const { periods } = unitOf(typed.unit);
      const names = typed.differs && periods > 1 ? PLACES.slice(0, periods) : ["amount"];
      const errors: Record<string, string> = typed.category_id === "" ? { category_id: "Choose what it is for." } : {};
      const amounts = names.map((name) => {
        const read = readMoney(String(typedAt(typed, name)) || (name === "amount" ? "" : "0"), currency);
        if ("problem" in read) errors[name] = read.problem;
        else if (isNegative(read.amount)) errors[name] = "Type an amount without a minus sign.";
        return "amount" in read ? read.amount : "";
      });
      if (Object.keys(errors).length > 0) return { errors };
      const fields: BudgetLineFields = {
        category_id: typed.category_id === "all" ? null : Number.parseInt(typed.category_id, 10),
        unit: typed.unit,
        carry_forward: typed.carry_forward && periods > 1,
        amounts: names.length === 1 ? Array.from({ length: periods }, () => amounts[0] ?? "") : amounts,
      };
      return { fields };
    },
    send: (fields: BudgetLineFields): Promise<unknown> =>
      line === undefined ? createBudgetLine(year, fields) : changeBudgetLine(line.id, { ...fields, version: line.version }),
    onSaved: () => {
      close();
      notify(line === undefined ? "The budget was created." : "The budget was changed.");
    },
  });
  const { values, text, set } = form;
  const { periods } = unitOf(values.unit);
  const taken = new Set(lines.filter((one) => one !== line).map(({ category_id }) => String(category_id ?? "all")));
  const offered = categories
    .filter(({ id, kind, is_active }) => kind === "expense" && (is_active || String(id) === values.category_id) && !taken.has(String(id)))
    .map(({ id }) => ({ value: String(id), label: sides.name({ category_id: id, account_id: null }) }))
    .sort((one, other) => one.label.localeCompare(other.label));
  const spent = (values.category_id === "all" ? before?.total : before?.spending.find(({ category_id }) => String(category_id) === values.category_id)?.total) ?? null;
  return (
    <FormDialog title={line ? `Change the budget for ${year}` : `New budget for ${year}`} submitLabel={line ? "Save" : "Create"} form={form} help="budgets" className="w-140">
      <SelectField
        label="For"
        {...text("category_id")}
        options={[
          ...(values.category_id === "" ? [{ value: "", label: "Choose ..." }] : []),
          ...(taken.has("all") ? [] : [{ value: "all", label: `${ALL_EXPENSES} together` }]),
          ...offered,
        ]}
        hint={spent !== null && !isZero(spent) ? `Spent in ${year - 1}: ${formatMoney(spent, currency)}` : "A category contains its subcategories."}
      />
      <div className="grid grid-cols-2 items-start gap-3">
        <SelectField label="Period" {...text("unit")} options={UNITS} onChange={(unit) => { set({ unit: unit as Unit }); }} />
        {!(values.differs && periods > 1) && <AmountField label={`Amount in ${currency}`} currency={currency} autoFocus={category !== undefined} {...text("amount")} />}
      </div>
      {periods > 1 && (
        <CheckField
          label={values.unit === "month" ? "Another amount for each month" : "Another amount for each quarter"}
          checked={values.differs}
          onChange={(differs) => {
            // Begin with the amount that was typed for all of them.
            const isFirst = differs && PLACES.every((place) => typedAt(values, place) === "");
            set({ differs, ...(isFirst && Object.fromEntries(PLACES.map((place) => [place, values.amount]))) });
          }}
        />
      )}
      {values.differs && periods > 1 && (
        <div className="grid grid-cols-4 gap-x-3 gap-y-2">
          {PLACES.slice(0, periods).map((place, index) => (
            <AmountField key={place} label={nameOfField(values.unit, index)} currency={currency} {...text(place as keyof Typed)} />
          ))}
        </div>
      )}
      {periods > 1 && (
        <CheckField
          label={`What is left over is added to the next ${values.unit}`}
          checked={values.carry_forward}
          onChange={(carry_forward) => {
            set({ carry_forward });
          }}
        />
      )}
    </FormDialog>
  );
}

export function AlertDialog({ state: { year, version, alert_percent } }: { state: BudgetState }) {
  const close = useClose();
  const form = useForm({
    initial: { alert_percent: String(alert_percent) },
    read: ({ alert_percent: typed }) => {
      const percent = /^\d{1,3}$/.test(typed.trim()) ? Number.parseInt(typed, 10) : 0;
      return percent >= 1 && percent <= 100 ? { fields: percent } : { errors: { alert_percent: "Type a number from 1 to 100." } };
    },
    send: (percent) => changeBudget(year, { version: version ?? 0, alert_percent: percent }),
    onSaved: () => {
      close();
      notify("The limit for the warnings was changed.");
    },
  });
  return (
    <FormDialog title={`Warnings for ${year}`} form={form}>
      <TextField
        label="Warn when this part of a budget is used, in percent"
        hint="Above 100 percent, there is always a warning."
        {...form.text("alert_percent")}
      />
    </FormDialog>
  );
}

export function CopyDialog({ year }: { year: number }) {
  const close = useClose();
  const { data: budgets } = useSuspenseQuery(budgetsQuery);
  const years = budgets.filter((one) => one.year !== year && one.lines > 0).map((one) => String(one.year)).reverse();
  const form = useForm({
    initial: { source_year: years.find((one) => one === String(year - 1)) ?? years[0] ?? "" },
    read: ({ source_year }) => (source_year === "" ? { errors: { source_year: "There is no other budget." } } : { fields: Number.parseInt(source_year, 10) }),
    send: (source_year) => copyBudget(year, { source_year }),
    onSaved: ({ count }) => {
      close();
      notify(count === 1 ? "One budget was copied." : `${count} budgets were copied.`);
    },
  });
  return (
    <FormDialog title={`Copy budgets to ${year}`} submitLabel="Copy" form={form}>
      <SelectField label="From the year" {...form.text("source_year")} options={years.map((one) => ({ value: one, label: one }))} />
      <p className="text-slate-600">What already has a budget in {year} stays as it is. Inactive categories are not copied.</p>
    </FormDialog>
  );
}

/** All periods of one budget. */
export function PeriodsDialog({ state: { year, base_currency: currency }, line, name }: { state: BudgetState; line: BudgetLine; name: string }) {
  const close = useClose();
  const carries = line.carry_forward;
  return (
    <Dialog title={`${name} in ${year}`} onClose={close} className="w-240">
      <DialogBody>
        <table className={TABLE}>
          <thead>
            <tr>
              <th className={HEAD}>Period</th>
              <th className={HEAD_AMOUNT}>Planned</th>
              {carries && <th className={HEAD_AMOUNT}>Left from before</th>}
              <th className={HEAD_AMOUNT}>Spent</th>
              <th className={HEAD_AMOUNT}>Remaining</th>
              <th className={cn(HEAD, "w-40")}>Used</th>
            </tr>
          </thead>
          <tbody>
            {line.periods.map((period) => (
              <tr key={period.date_from} className={BODY_ROW}>
                <td className={CELL}>{nameOfPeriod(line.unit, period)}</td>
                <td className={cn(CELL, NUMBER)}><Money amount={period.planned} currency={currency} /></td>
                {carries && <td className={cn(CELL, NUMBER)}><Money amount={period.carried} currency={currency} /></td>}
                <td className={cn(CELL, NUMBER)}>
                  <Sum amount={period.actual} currency={currency} title={`${name}, ${nameOfPeriod(line.unit, period)}`} wanted={spentIn(line.category_id, period)} />
                </td>
                <td className={cn(CELL, NUMBER)}><Money amount={period.remaining} currency={currency} /></td>
                <td className={CELL}><Used period={period} /></td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t border-slate-300 font-semibold">
              <td className={CELL}>{year}</td>
              <td className={cn(CELL, NUMBER)}><Money amount={line.planned} currency={currency} /></td>
              {carries && <td />}
              <td className={cn(CELL, NUMBER)}><Money amount={line.actual} currency={currency} /></td>
              <td colSpan={2} />
            </tr>
          </tfoot>
        </table>
      </DialogBody>
      <DialogButtons>
        <Button autoFocus onClick={close}>Close</Button>
      </DialogButtons>
    </Dialog>
  );
}
