import { useSuspenseQuery } from "@tanstack/react-query";
import { changeSecurity, createSecurity, type Security, type SecurityFields } from "../../api/client";
import { currenciesQuery, preferencesQuery } from "../../api/queries";
import { useClose } from "../../components/dialogs";
import { CheckField, LongTextField, SelectField, TextField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { notify } from "../../components/Notices";
import { useForm } from "../../components/useForm";

type Kind = SecurityFields["security_type"];
export const KINDS: Readonly<Record<Kind, string>> = {
  stock: "Stock", etf: "ETF", mutual_fund: "Mutual fund", bond: "Bond", other: "Other",
};
const HUNDREDTH: Readonly<Record<string, string>> = { ILS: "agorot", USD: "cents", EUR: "cents", GBP: "pence" };
/** How the price of a security has to be understood. */
export const unitOf = ({ is_in_hundredths, currency_code }: Pick<Security, "is_in_hundredths" | "currency_code">) =>
  is_in_hundredths ? `${currency_code}, in ${HUNDREDTH[currency_code] ?? "hundredths"}` : currency_code;

interface SecurityDialogProps {
  /** The one that is changed. Without it, a new one is created. */
  security?: Security;
  name?: string;
  onCreated?: (id: number, name: string) => void;
}

export function SecurityDialog({ security, name = "", onCreated }: SecurityDialogProps) {
  const close = useClose();
  const { data: currencies } = useSuspenseQuery(currenciesQuery);
  const { data: { base_currency } } = useSuspenseQuery(preferencesQuery);
  const isFixed = security?.has_transactions ?? false;
  const form = useForm({
    initial: {
      name: security?.name ?? name,
      symbol: security?.symbol ?? "",
      exchange: security?.exchange ?? "",
      currency_code: security?.currency_code ?? base_currency,
      security_type: security?.security_type ?? ("stock"),
      is_in_hundredths: security?.is_in_hundredths ?? false,
      whole_shares_only: security?.whole_shares_only ?? false,
      notes: security?.notes ?? "",
    },
    read: (typed) =>
      typed.name.trim() === ""
        ? { errors: { name: "Enter a name." } }
        : { fields: { ...typed, is_active: security?.is_active ?? true } },
    send: async (fields: SecurityFields) => {
      if (security === undefined) return { id: (await createSecurity(fields)).id, name: fields.name.trim() };
      await changeSecurity(security.id, { ...fields, version: security.version });
      return { id: security.id, name: fields.name.trim() };
    },
    onSaved: (saved) => {
      close();
      if (security === undefined) onCreated?.(saved.id, saved.name);
      notify(security ? "The security was changed." : "The security was created.");
    },
  });
  const { values, text, set } = form;
  const hundredth = HUNDREDTH[values.currency_code] ?? "hundredths";
  return (
    <FormDialog title={security ? "Edit security" : "New security"} submitLabel={security ? "Save" : "Create"} form={form}>
      <TextField label="Name" {...text("name")} />
      <div className="grid grid-cols-2 gap-3">
        <TextField label="Symbol" {...text("symbol")} hint="For example the ticker, or the number at the stock exchange." />
        <TextField label="Exchange" {...text("exchange")} />
        <SelectField
          label="Kind"
          {...text("security_type")}
          onChange={(security_type) => {
            set({ security_type: security_type as Kind });
          }}
          options={Object.entries(KINDS).map(([value, label]) => ({ value, label }))}
        />
        <SelectField
          label="Currency"
          {...text("currency_code")}
          disabled={isFixed}
          options={currencies.map(({ code, name: own }) => ({ value: code, label: `${code} - ${own}` }))}
          hint={isFixed ? "Fixed, because there are transactions." : "In which it is traded."}
        />
      </div>
      <SelectField
        label="Prices"
        {...text("is_in_hundredths")}
        disabled={isFixed}
        value={values.is_in_hundredths ? "hundredths" : "whole"}
        onChange={(value) => {
          set({ is_in_hundredths: value === "hundredths" });
        }}
        options={[
          { value: "whole", label: `In ${values.currency_code}` },
          { value: "hundredths", label: `In ${hundredth}, such as shares in Tel Aviv, or per 100 of a bond` },
        ]}
        hint={
          values.is_in_hundredths
            ? `100 shares at a price of 3,500 cost 3,500.00 ${values.currency_code}.`
            : `100 shares at a price of 35 cost 3,500.00 ${values.currency_code}.`
        }
      />
      <CheckField
        label="Only whole shares can be bought"
        checked={values.whole_shares_only}
        onChange={(whole_shares_only) => {
          set({ whole_shares_only });
        }}
      />
      <LongTextField label="Notes" {...text("notes")} />
    </FormDialog>
  );
}
