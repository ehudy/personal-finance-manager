import { changePreferences, type Preferences } from "../../api/client";
import { AmountField, CheckField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { useClose } from "../../components/dialogs";
import { useForm } from "../../components/useForm";
import { formatMoney, readMoney } from "../../lib/money";

type Lines = Pick<Preferences, "reference_lines" | "upper_reference" | "lower_reference">;

const shown = (amount: string) => (amount === "" ? "" : formatMoney(amount));

/** The two lines across the chart of income and expenses. */
export function ReferenceDialog({ lines, currency }: { lines: Lines; currency: string }) {
  const close = useClose();
  const form = useForm({
    initial: { reference_lines: lines.reference_lines, upper_reference: shown(lines.upper_reference), lower_reference: shown(lines.lower_reference) },
    read: (values) => {
      const read = (typed: string) => (typed.trim() === "" ? { amount: "" } : readMoney(typed, currency));
      const [upper, lower] = [read(values.upper_reference), read(values.lower_reference)];
      if ("problem" in upper) return { errors: { upper_reference: upper.problem } };
      if ("problem" in lower) return { errors: { lower_reference: lower.problem } };
      return { fields: { reference_lines: values.reference_lines, upper_reference: upper.amount, lower_reference: lower.amount } };
    },
    send: changePreferences,
    onSaved: close,
  });
  return (
    <FormDialog title="Reference lines" form={form}>
      <p className="text-slate-600">
        Two lines across the chart help to see at once which months were better or worse than usual, or than you planned.
      </p>
      <CheckField label="Show the lines" checked={form.values.reference_lines} onChange={(reference_lines) => { form.set({ reference_lines }); }} />
      <AmountField
        label={`Upper line, an amount for one month in ${currency}`} currency={currency} {...form.text("upper_reference")}
        hint="For example the income you count on. Empty: the average income of the complete months in the report."
      />
      <AmountField
        label={`Lower line, an amount for one month in ${currency}`} currency={currency} {...form.text("lower_reference")}
        hint="For example the most you want to spend. Empty: the average expenses of the complete months in the report."
      />
    </FormDialog>
  );
}
