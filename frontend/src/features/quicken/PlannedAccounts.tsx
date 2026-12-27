import { useSuspenseQuery } from "@tanstack/react-query";
import type { QuickenChoices, QuickenPreview } from "../../api/client";
import { accountsQuery, accountTypesQuery, currenciesQuery } from "../../api/queries";
import { SELECT } from "../../components/inputs";
import { BODY_ROW, CELL, HEAD, HEAD_AMOUNT, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay } from "../../lib/dates";
import { formatMoney } from "../../lib/money";
import { byName } from "../../lib/sort";

type Planned = QuickenPreview["accounts"][number];
type Choice = QuickenChoices["accounts"][number];

const DEBTS = "Loans and other debts";
const TYPES: Readonly<Record<string, string>> = {
  bank: "Bank", cash: "Cash", ccard: "Credit card", "oth a": "Asset", "oth l": "Liability", invst: "Investment", port: "Investment",
};

function Select({ label, value, options, onChange }: {
  label: string; value: string; options: readonly { value: string; label: string }[]; onChange: (value: string) => void;
}) {
  return (
    <select className={SELECT} aria-label={label} value={value} onChange={(event) => { onChange(event.target.value); }}>
      {options.map((option) => (
        <option key={option.value} value={option.value}>{option.label}</option>
      ))}
    </select>
  );
}

/** Which account here every account of Quicken becomes. A new one needs a type and a currency. */
export function PlannedAccounts({ planned, choices, onChange }: {
  planned: readonly Planned[]; choices: QuickenChoices["accounts"]; onChange: (accounts: QuickenChoices["accounts"]) => void;
}) {
  const { data: accounts } = useSuspenseQuery(accountsQuery);
  const { data: types } = useSuspenseQuery(accountTypesQuery);
  const { data: currencies } = useSuspenseQuery(currenciesQuery);
  const existing = accounts.filter(({ is_archived }) => !is_archived).sort(byName);
  const targets = [
    { value: "", label: "New account" },
    ...existing.map(({ id, name, currency_code }) => ({ value: String(id), label: `${name} (${currency_code})` })),
  ];
  const kinds = [
    ...types.map(({ id, name }) => ({ value: String(id), label: name })),
    ...(types.some(({ name }) => name === DEBTS) ? [] : [{ value: "", label: DEBTS }]),
  ];

  function change({ name, account_id, account_type_id }: Planned, changes: Partial<Choice>) {
    const earlier = choices.find((one) => one.name === name) ?? { name, account_id, account_type_id, currency_code: null };
    onChange([...choices.filter((one) => one.name !== name), { ...earlier, ...changes }]);
  }

  return (
    <table className={TABLE} aria-label="Accounts">
      <thead>
        <tr>
          <th className={HEAD}>In Quicken</th>
          <th className={cn(HEAD, "w-[20%]")}>Becomes</th>
          <th className={cn(HEAD, "w-[17%]")}>Type</th>
          <th className={cn(HEAD, "w-24")}>Currency</th>
          <th className={cn(HEAD, "w-52")}>Entries</th>
          <th className={cn(HEAD_AMOUNT, "w-32")}>Opening balance</th>
          <th className={cn(HEAD_AMOUNT, "w-32")}>Balance at the end</th>
        </tr>
      </thead>
      <tbody>
        {planned.map((one) => (
          <tr key={one.name} className={BODY_ROW}>
            <td className={CELL}>
              <bdi>{one.name}</bdi>
              <span className="block text-slate-500">
                {one.quicken_type === "" ? "Only named in transfers" : (TYPES[one.quicken_type.toLowerCase()] ?? one.quicken_type)}
                {one.is_named_by_file && ", named like the file"}
              </span>
            </td>
            <td className={CELL}>
              <Select
                label={`Account for ${one.name}`}
                value={one.account_id === null ? "" : String(one.account_id)}
                options={targets}
                onChange={(value) => {
                  const account_id = value === "" ? null : Number.parseInt(value, 10);
                  change(one, { account_id, currency_code: null });
                }}
              />
              {one.account_id === null && one.new_name !== one.name && (
                <span className="text-slate-500">Named <bdi>{one.new_name}</bdi></span>
              )}
            </td>
            {one.account_id === null ? (
              <>
                <td className={CELL}>
                  <Select
                    label={`Type of ${one.name}`}
                    value={one.account_type_id === null ? "" : String(one.account_type_id)}
                    options={kinds}
                    onChange={(value) => { change(one, { account_type_id: value === "" ? null : Number.parseInt(value, 10) }); }}
                  />
                </td>
                <td className={CELL}>
                  <Select
                    label={`Currency of ${one.name}`}
                    value={one.currency_code}
                    options={currencies.map(({ code }) => ({ value: code, label: code }))}
                    onChange={(currency_code) => { change(one, { currency_code }); }}
                  />
                </td>
              </>
            ) : (
              <>
                <td className={CELL}>{types.find(({ id }) => id === one.account_type_id)?.name}</td>
                <td className={CELL}>{one.currency_code}</td>
              </>
            )}
            <td className={cn(CELL, "tabular-nums")}>
              {one.records.toLocaleString("en")}
              {one.new !== one.records && `, ${one.new.toLocaleString("en")} new`}
              {one.date_from && one.date_to && (
                <span className="block text-slate-500">{formatDay(one.date_from)} to {formatDay(one.date_to)}</span>
              )}
            </td>
            <td className={cn(CELL, NUMBER)}>{one.quicken_type !== "" && formatMoney(one.opening_balance)}</td>
            <td className={cn(CELL, NUMBER)}>{one.quicken_type !== "" && formatMoney(one.quicken_balance)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
