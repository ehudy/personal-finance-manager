import { useSuspenseQueries } from "@tanstack/react-query";
import { type Account, type AccountFields, changeAccount, createAccount } from "../../api/client";
import { accountsQuery, accountTypesQuery, currenciesQuery, preferencesQuery } from "../../api/queries";
import { useClose } from "../../components/dialogs";
import { AmountField, CheckField, DateField, LongTextField, SelectField, TextField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { notify } from "../../components/Notices";
import { type Errors, useForm } from "../../components/useForm";
import { formatDay, readDay, today } from "../../lib/dates";
import { formatMoney, isNegative, isZero, readMoney } from "../../lib/money";
import { readRate, typedRate } from "../../lib/rates";
import { byName } from "../../lib/sort";
import { METHODS, USUAL } from "../investments/trade";
import { RateField } from "../rates/RateField";

const id = (text: string) => Number.parseInt(text, 10);

interface AccountDialogProps {
  account?: Account;
  /** The user wants to change the opening balance. */
  beginsAtBalance?: boolean;
}

/** Creates an account, or changes the given one. */
export function AccountDialog({ account, beginsAtBalance = false }: AccountDialogProps) {
  const close = useClose();
  const [types, currencies, preferences, accounts] = useSuspenseQueries({
    queries: [accountTypesQuery, currenciesQuery, preferencesQuery, accountsQuery],
  });
  const oldType = types.data.find((type) => type.id === account?.account_type_id);
  /** Empty if the subtype belongs to another type, because the user has chosen a different type since then. */
  const subtypeOf = (typed: { account_type_id: string; account_subtype_id: string }) => {
    const owner = types.data.find((type) => type.subtypes.some((one) => String(one.id) === typed.account_subtype_id));
    return owner && String(owner.id) !== typed.account_type_id ? "" : typed.account_subtype_id;
  };
  const isInvestment = (typed: { account_type_id: string }) =>
    types.data.find((type) => String(type.id) === typed.account_type_id)?.behavior === "investment";
  const isFixed = account?.has_entries ?? false;
  const { base_currency: base } = preferences.data;
  /** Nothing is worth nothing in every currency. */
  const needsRate = (currency: string, balance: string) => {
    const reading = readMoney(balance, currency);
    return currency !== base && "amount" in reading && !isZero(reading.amount);
  };
  const possibleTypes = types.data.filter(
    (type) =>
      type === oldType ||
      (type.is_active &&
        (!isFixed || (type.ledger_class === oldType?.ledger_class && type.behavior === oldType.behavior))),
  );

  const form = useForm({
    initial: {
      name: account?.name ?? "",
      account_type_id: String(account?.account_type_id ?? possibleTypes[0]?.id ?? ""),
      account_subtype_id: String(account?.account_subtype_id ?? ""),
      currency_code: account?.currency_code ?? base,
      opening_date: formatDay(account?.opening_date ?? today()),
      opening_balance: formatMoney(account?.opening_balance ?? "0.00"),
      opening_rate: typedRate(account?.opening_rate ?? null) ?? "",
      institution: account?.institution ?? "",
      reference: account?.reference ?? "",
      comments: account?.comments ?? "",
      is_favorite: account?.is_favorite ?? false,
      linked_account_id: String(account?.linked_account_id ?? ""),
      cost_method: account?.cost_method ?? "",
    },
    read: (typed) => {
      const day = readDay(typed.opening_date);
      const balance = readMoney(typed.opening_balance, typed.currency_code);
      const isRateUsed = typed.opening_rate.trim() !== "" && needsRate(typed.currency_code, typed.opening_balance);
      const rate = isRateUsed ? readRate(typed.opening_rate) : null;
      const subtype = subtypeOf(typed);
      const errors: Errors = {
        ...(typed.name.trim() === "" && { name: "Enter a name." }),
        ...(typed.account_type_id === "" && { account_type_id: "All account types are hidden. Offer one in the settings." }),
        ...(day === null && { opening_date: "Enter a date as day/month/year, for example 05/01/2026." }),
        ...("problem" in balance && { opening_balance: balance.problem }),
        ...(rate && "problem" in rate && { opening_rate: rate.problem }),
      };
      if (day === null || "problem" in balance || Object.keys(errors).length > 0) return { errors };
      const fields: AccountFields = {
        ...typed,
        account_type_id: id(typed.account_type_id),
        account_subtype_id: subtype === "" ? null : id(subtype),
        opening_date: day,
        opening_balance: balance.amount,
        opening_rate: rate && "rate" in rate ? rate.rate : null,
        is_archived: account?.is_archived ?? false,
        linked_account_id: isInvestment(typed) && typed.linked_account_id !== "" ? id(typed.linked_account_id) : null,
        cost_method: isInvestment(typed) && typed.cost_method !== "" ? (typed.cost_method as AccountFields["cost_method"]) : null,
      };
      return { fields };
    },
    send: async (fields: AccountFields) => {
      if (account) await changeAccount(account.id, { ...fields, version: account.version });
      else await createAccount(fields);
    },
    onSaved: () => {
      close();
      notify(account ? "The account was changed." : "The account was created.");
    },
  });

  const { values, text, set } = form;
  const type = possibleTypes.find((possible) => possible.id === id(values.account_type_id));
  const subtypes = type?.subtypes.filter(
    (subtype) => subtype.is_active || subtype.id === account?.account_subtype_id,
  );
  const typedBalance = readMoney(values.opening_balance, values.currency_code);
  const isDebt = type?.ledger_class === "liability";
  const isPositiveDebt =
    isDebt && "amount" in typedBalance && !isZero(typedBalance.amount) && !isNegative(typedBalance.amount);
  const typedDay = readDay(values.opening_date);
  const payers = accounts.data
    .filter(({ id: own, account_type_id, is_archived }) =>
      own === account?.linked_account_id ||
      (!is_archived && own !== account?.id && types.data.find((one) => one.id === account_type_id)?.behavior === "standard"))
    .sort(byName);

  return (
    <FormDialog
      title={account ? "Edit account" : "New account"}
      submitLabel={account ? "Save" : "Create"}
      form={form}
      className="w-140"
    >
      <TextField label="Name" {...text("name")} />
      <div className="grid gap-3 sm:grid-cols-2">
        <SelectField
          label="Type"
          {...text("account_type_id")}
          options={possibleTypes.map((possible) => ({ value: String(possible.id), label: possible.name }))}
          hint={isFixed && "Only similar types, because the account has entries."}
        />
        <SelectField
          label="Subtype"
          {...text("account_subtype_id")}
          value={subtypeOf(values)}
          disabled={!subtypes?.length}
          options={[
            { value: "", label: "None" },
            ...(subtypes ?? []).map((subtype) => ({ value: String(subtype.id), label: subtype.name })),
          ]}
          hint={!subtypes?.length && "You can add subtypes in the settings."}
        />
        <SelectField
          label="Currency"
          {...text("currency_code")}
          onChange={(currency_code) => {
            set({ currency_code, opening_rate: "" }); // a typed rate was for the other currency
          }}
          disabled={isFixed}
          options={currencies.data.map(({ code, name }) => ({ value: code, label: `${code} - ${name}` }))}
          hint={isFixed && "Fixed, because the account has entries."}
        />
        <div className="max-sm:hidden" />
        <DateField
          label="Opening date"
          {...text("opening_date")}
          hint={
            typedDay !== null && typedDay > today()
              ? "This date is in the future."
              : "The first day on which you keep this account here."
          }
        />
        <AmountField
          label="Opening balance"
          autoFocus={beginsAtBalance}
          {...text("opening_balance")}
          currency={values.currency_code}
          hint={
            isPositiveDebt
              ? "This would mean that you are owed money. Type a minus sign before a debt."
              : isDebt
                ? "What you owe, with a minus sign, for example -420.00."
                : type?.behavior === "valued"
                  ? "What it was worth on this day, or 0 if you only know that later."
                  : "The balance at the start of this day."
          }
        />
        {needsRate(values.currency_code, values.opening_balance) && (
          <>
            <RateField
              {...text("opening_rate")}
              currency={values.currency_code}
              base={base}
              day={typedDay}
              recorded={account && typedDay === account.opening_date ? account.opening_rate : null}
            />
            <div className="max-sm:hidden" />
          </>
        )}
        {isInvestment(values) && (
          <>
            <SelectField
              label="Cash"
              {...text("linked_account_id")}
              options={[
                { value: "", label: "Kept in this account" },
                ...payers.map((one) => ({ value: String(one.id), label: `In ${one.name} (${one.currency_code})` })),
              ]}
              hint={
                values.linked_account_id === ""
                  ? "Purchases and sales change the cash balance of this account."
                  : "Purchases are paid from the linked account, and sales go there. This account only has securities."
              }
            />
            <SelectField
              label="Cost of sold shares"
              {...text("cost_method")}
              options={[
                { value: "", label: `As in the settings: ${METHODS[preferences.data.cost_method].name}` },
                ...USUAL.map((method) => ({ value: method, label: METHODS[method].name })),
              ]}
              hint="Another method can be chosen for each sale."
            />
          </>
        )}
        <TextField label="Financial institution" {...text("institution")} />
        <TextField label="Reference" {...text("reference")} hint="For example the account number." />
      </div>
      <LongTextField label="Comments" {...text("comments")} />
      <CheckField
        label="Show in the favorites, at the top of the sidebar"
        checked={values.is_favorite}
        onChange={(checked) => {
          set({ is_favorite: checked });
        }}
      />
    </FormDialog>
  );
}
