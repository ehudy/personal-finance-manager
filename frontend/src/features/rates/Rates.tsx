import { keepPreviousData, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { Pencil, Trash2 } from "lucide-react";
import { useState } from "react";
import { deleteRate, type StoredRate } from "../../api/client";
import { currenciesQuery, preferencesQuery, ratesQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { DeleteDialog } from "../../components/DeleteDialog";
import { useDialogs } from "../../components/dialogs";
import { SelectField } from "../../components/fields";
import { Menu } from "../../components/Menu";
import { ProblemBox } from "../../components/ProblemBox";
import { BODY_ROW, CELL, CELL_MENU, HEAD, HEAD_MENU, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay } from "../../lib/dates";
import { equation, sourceName } from "../../lib/rates";
import { MissingRates } from "./MissingRates";
import { RateDialog } from "./RateDialogs";

const [FIRST, MORE, MOST] = [10, 100, 1000];

function RateRow({ rate }: { rate: StoredRate }) {
  const dialogs = useDialogs();
  const { from_currency, to_currency, date } = rate;
  const name = `${from_currency} in ${to_currency} on ${formatDay(date)}`;
  return (
    <tr className={BODY_ROW}>
      <td className={cn(CELL, "tabular-nums")}>{formatDay(date)}</td>
      <td className={CELL}>
        1 {from_currency} in {to_currency}
      </td>
      <td className={cn(CELL, NUMBER)}>{rate.rate}</td>
      <td className={CELL}>{sourceName(rate.source)}</td>
      <td className={CELL_MENU}>
        <Menu
          label={`Actions for ${name}`}
          items={[
            {
              label: "Edit ...",
              icon: Pencil,
              onSelect: () => {
                dialogs.open(<RateDialog rate={rate} />);
              },
            },
            {
              label: "Delete ...",
              icon: Trash2,
              danger: true,
              onSelect: () => {
                dialogs.open(
                  <DeleteDialog
                    what="rate"
                    name={`${equation([from_currency, to_currency], rate.rate)}, ${formatDay(date)}`}
                    send={() => deleteRate(rate)}
                  >
                    <p className="mt-2">Entries that already used it keep it.</p>
                  </DeleteDialog>,
                );
              },
            },
          ]}
        />
      </td>
    </tr>
  );
}

/** The stored rates, the latest first. */
export function Rates() {
  const { data: currencies } = useSuspenseQuery(currenciesQuery);
  const { data: { base_currency: base } } = useSuspenseQuery(preferencesQuery);
  const [currency, setCurrency] = useState("");
  const [limit, setLimit] = useState(FIRST);
  const { data, error } = useQuery({ ...ratesQuery(currency, limit), placeholderData: keepPreviousData });
  const isEmpty = data?.count === 0;

  return (
    <>
      <MissingRates base={base} />
      {error && <ProblemBox problem={error} />}
      {isEmpty && currency === "" && (
        <p className="max-w-xl text-slate-600">
          No rates are stored yet. You need them only for accounts and purchases in another currency than {base}. Type
          them, or get them from the internet.
        </p>
      )}
      {data && !(isEmpty && currency === "") && (
        <>
          <div className="mb-2 w-60">
            <SelectField
              label="Currency"
              value={currency}
              options={[{ value: "", label: "All" }, ...currencies.map(({ code, name }) => ({ value: code, label: `${code} - ${name}` }))]}
              onChange={(code) => {
                setCurrency(code);
                setLimit(FIRST);
              }}
            />
          </div>
          <table className={TABLE}>
            <thead>
              <tr>
                <th className={cn(HEAD, "w-28")}>Date</th>
                <th className={HEAD}>Currencies</th>
                <th className={cn(HEAD, "w-36 text-right")}>Rate</th>
                <th className={cn(HEAD, "w-56")}>Source</th>
                <th className={HEAD_MENU}>
                  <span className="sr-only">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {data.rates.map((rate) => (
                <RateRow key={rate.id} rate={rate} />
              ))}
            </tbody>
          </table>
          <div className="mt-2 flex min-h-7 items-center gap-3 text-sm text-slate-500">
            {isEmpty ? "No rates are stored for this currency."
              : data.count > data.rates.length ? `The latest ${data.rates.length} of ${data.count} rates.`
              : data.count === 1 ? "1 rate" : `${data.count} rates`}
            {data.count > data.rates.length && limit < MOST && (
              <Button
                size="small"
                onClick={() => {
                  setLimit(Math.min(MOST, limit + MORE));
                }}
              >
                Show more
              </Button>
            )}
          </div>
        </>
      )}
    </>
  );
}
