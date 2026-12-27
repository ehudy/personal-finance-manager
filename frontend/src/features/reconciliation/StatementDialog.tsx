import { flushSync } from "react-dom";
import { type Account, beginStatement, changeStatement, type StatementFields } from "../../api/client";
import { useClose } from "../../components/dialogs";
import { AmountField, DateField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { type Errors, useForm } from "../../components/useForm";
import { formatDay, readDay } from "../../lib/dates";
import { add, formatMoney, isNegative, isZero, negate, readMoney } from "../../lib/money";
import { quoted } from "../../lib/names";

type Typed = Record<"statement_start" | "statement_end" | "opening_balance" | "closing_balance", string>;

function read(values: Typed, currency: string): { fields: StatementFields } | { errors: Errors } {
  const errors: Record<string, string> = {};
  const day = (name: "statement_start" | "statement_end") => {
    const found = readDay(values[name]);
    if (found === null) errors[name] = "Enter a date as day/month/year, for example 31/01/2026.";
    return found ?? "";
  };
  const amount = (name: "opening_balance" | "closing_balance") => {
    const reading = readMoney(values[name], currency);
    if ("problem" in reading) errors[name] = reading.problem;
    return "amount" in reading ? reading.amount : "";
  };
  const fields = {
    statement_start: day("statement_start"), statement_end: day("statement_end"),
    opening_balance: amount("opening_balance"), closing_balance: amount("closing_balance"),
  };
  return Object.keys(errors).length > 0 ? { errors } : { fields };
}

interface StatementDialogProps {
  account: Account;
  /** The statement that is changed, or else what the next one probably begins with. */
  known: Pick<StatementFields, "statement_start" | "opening_balance"> & Partial<StatementFields>;
  target?: number;
  /** The opening balance of the account and everything that was reconciled since then. */
  reconciled: string;
  isDebt: boolean;
  onSaved?: (id: number) => void;
}

/** What stands on a statement of the bank: its dates and its two balances. */
export function StatementDialog({ account, known, target, reconciled, isDebt, onSaved }: StatementDialogProps) {
  const close = useClose();
  const currency = account.currency_code;
  const form = useForm({
    initial: {
      statement_start: formatDay(known.statement_start),
      statement_end: known.statement_end === undefined ? "" : formatDay(known.statement_end),
      opening_balance: formatMoney(known.opening_balance),
      closing_balance: known.closing_balance === undefined ? "" : formatMoney(known.closing_balance),
    },
    read: (values: Typed) => read(values, currency),
    send: async (fields) => {
      if (target === undefined) return (await beginStatement(account.id, fields)).id;
      await changeStatement(target, fields);
      return target;
    },
    onSaved: (id) => {
      flushSync(close); // at once, so that the form does not ask whether it may be left
      onSaved?.(id);
    },
  });
  const opening = readMoney(form.values.opening_balance, currency);
  const gap = "amount" in opening ? add([opening.amount, negate(reconciled)]) : "0.00";
  return (
    <FormDialog
      title={target === undefined ? `New statement of ${quoted(account.name)}` : "Change the statement"}
      submitLabel={target === undefined ? "Start" : "Save"}
      help="reconciliation"
      form={form}
    >
      <div className="grid grid-cols-2 gap-3 max-md:grid-cols-1">
        <DateField label="The statement begins on" {...form.text("statement_start")} />
        <DateField label="Closing date" autoFocus {...form.text("statement_end")} />
        <AmountField label={`Previous reconciled balance (${currency})`} currency={currency} {...form.text("opening_balance")} />
        <AmountField
          label={`Closing balance (${currency})`}
          currency={currency}
          {...form.text("closing_balance")}
          {...(isDebt && { hint: "What you owe, with a minus sign, for example -420.00." })}
        />
      </div>
      {!isZero(gap) && (
        <p className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900">
          The entries that are reconciled so far lead to {formatMoney(reconciled, currency)}, which is{" "}
          {formatMoney(isNegative(gap) ? negate(gap) : gap, currency)} {isNegative(gap) ? "more" : "less"} than this balance.
          Perhaps a statement is missing in between, or a reconciled entry was changed.
        </p>
      )}
    </FormDialog>
  );
}
