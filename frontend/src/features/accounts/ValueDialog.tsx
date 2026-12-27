import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { type Account, changeValuation, createValuation, type Row, type ValuationFields } from "../../api/client";
import { expectedValueQuery } from "../../api/queries";
import { useClose } from "../../components/dialogs";
import { AmountField, DateField, TextField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { notify } from "../../components/Notices";
import { useForm } from "../../components/useForm";
import { formatDay, readDay, today } from "../../lib/dates";
import { add, formatMoney, isNegative, isZero, negate, readMoney } from "../../lib/money";

/** A value that was already stated. */
export interface Stated {
  transactionId: number;
  version: number;
  date: string;
  value: string;
  comment: string | null;
}

export const statedIn = (row: Row): Stated => ({
  transactionId: row.transaction_id, version: row.version, date: row.date, value: row.stated_value ?? "0.00", comment: row.comment,
});

/** What the value means: how much of the difference is growth. Contributions are never counted twice. */
function Meaning({ account, day, typed, without }: { account: Account; day: string | null; typed: string; without: number | null }) {
  const isAsked = day !== null && day <= today() && day >= account.opening_date;
  const { data } = useQuery({ ...expectedValueQuery(account.id, day ?? "", without), enabled: isAsked });
  const reading = readMoney(typed, account.currency_code);
  if (!isAsked || data === undefined) return null;
  const money = (amount: string) => formatMoney(amount, account.currency_code);
  const growth = "amount" in reading ? add([reading.amount, negate(data.value)]) : null;
  return (
    <output aria-label="What it means" className="block rounded-md bg-slate-50 px-3 py-2 text-sm">
      <p>
        {data.valued_on === null
          ? "With its opening balance and what was paid in and out"
          : `With the value of ${formatDay(data.valued_on)} and what was paid in and out since then`}
        , the account has {money(data.value)}.
      </p>
      {growth !== null && (
        <p className="mt-1 font-medium">
          {isZero(growth)
            ? "This is the same value, without growth or loss."
            : isNegative(growth)
              ? `The rest is a loss of ${money(negate(growth))}.`
              : `The rest is growth of ${money(growth)}.`}
        </p>
      )}
    </output>
  );
}

/** States what an account was worth at the end of a day, or corrects that. */
export function ValueDialog({ account, stated, onSaved }: {
  account: Account; stated?: Stated; onSaved?: (transactionId: number) => void;
}) {
  const close = useClose();
  const [request_id] = useState(() => crypto.randomUUID()); // so that nothing is saved twice if an answer is lost
  const form = useForm({
    initial: { date: formatDay(stated?.date ?? today()), value: stated ? formatMoney(stated.value) : "", comment: stated?.comment ?? "" },
    read: (typed): { fields: ValuationFields } | { errors: Record<string, string> } => {
      const date = readDay(typed.date);
      const value = readMoney(typed.value, account.currency_code);
      if (date === null || "problem" in value) {
        return {
          errors: {
            ...(date === null && { date: "Enter a date as day/month/year, for example 31/03/2026." }),
            ...("problem" in value && { value: value.problem }),
          },
        };
      }
      return { fields: { date, value: value.amount, comment: typed.comment } };
    },
    send: async (fields: ValuationFields) => {
      if (stated === undefined) return (await createValuation(account.id, { ...fields, request_id })).id;
      await changeValuation(stated.transactionId, { ...fields, version: stated.version });
      return stated.transactionId;
    },
    onSaved: (id) => {
      close();
      notify(stated ? "The value was changed." : "The value was saved.");
      onSaved?.(id);
    },
  });
  const { text, values } = form;
  return (
    <FormDialog title={stated ? "Change the stated value" : "State the value"} form={form}>
      <div className="grid grid-cols-2 gap-3">
        <DateField label="At the end of" {...text("date")} hint="For example the date of the statement." />
        <AmountField label="Value" {...text("value")} currency={account.currency_code} autoFocus />
      </div>
      <Meaning account={account} day={readDay(values.date)} typed={values.value} without={stated?.transactionId ?? null} />
      <TextField label="Comment" {...text("comment")} />
      <p className="text-sm text-slate-600">
        Enter contributions and withdrawals as transfers, also later. The value that you state here stays the same, and only the
        growth is calculated again.
      </p>
    </FormDialog>
  );
}
