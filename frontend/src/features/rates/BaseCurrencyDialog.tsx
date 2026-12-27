import { useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { changeBaseCurrency } from "../../api/client";
import { basePreviewQuery, currenciesQuery, preferencesQuery } from "../../api/queries";
import { useClose } from "../../components/dialogs";
import { SelectField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { notify } from "../../components/Notices";
import { ProblemBox } from "../../components/ProblemBox";
import { useForm } from "../../components/useForm";
import { MissingList } from "./MissingRates";

/** Changes the currency of all totals. First, it shows what that means and which rates are missing for it. */
export function BaseCurrencyDialog() {
  const close = useClose();
  const { data: currencies } = useSuspenseQuery(currenciesQuery);
  const { data: { base_currency: base } } = useSuspenseQuery(preferencesQuery);
  const form = useForm({
    initial: { currency: "" },
    read: ({ currency }) => (currency === "" ? { errors: { currency: "Choose a currency." } } : { fields: currency }),
    send: changeBaseCurrency,
    onSaved: () => {
      close();
      notify(`The base currency is now ${wanted}.`);
    },
  });
  const wanted = form.values.currency;
  const { data: preview, error } = useQuery({ ...basePreviewQuery(wanted), enabled: wanted !== "" });

  return (
    <FormDialog title="Change the base currency" submitLabel="Change" form={form}>
      <SelectField
        label="New base currency"
        {...form.text("currency")}
        options={[
          { value: "", label: "" },
          ...currencies.filter(({ code }) => code !== base).map(({ code, name }) => ({ value: code, label: `${code} - ${name}` })),
        ]}
      />
      <p>
        All totals are then in this currency, and the value of every entry is calculated again. The amounts and the
        rates that belong to your entries stay as they are, so you can also change back. A safety copy is made first.
      </p>
      {preview && (
        <div role="status">
          {preview.missing.length === 0 ? (
            <p>
              {preview.count === 1 ? "1 entry" : `${preview.count} entries`} will be calculated again. All necessary
              rates are known.
            </p>
          ) : (
            <div className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2">
              <p>No rate is stored for these entries. Their value in {wanted} will be unknown until there is one:</p>
              <MissingList missing={preview.missing} />
            </div>
          )}
        </div>
      )}
      {error && <ProblemBox problem={error} />}
    </FormDialog>
  );
}
