import { useSuspenseQueries, useSuspenseQuery } from "@tanstack/react-query";
import { type Security, savePrices } from "../../api/client";
import { portfolioQuery, pricesQuery, securitiesQuery } from "../../api/queries";
import { useClose } from "../../components/dialogs";
import { DateField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { OneLine } from "../../components/inputs";
import { notify } from "../../components/Notices";
import { useForm } from "../../components/useForm";
import { cn } from "../../lib/cn";
import { formatDay, readDay } from "../../lib/dates";
import { formatNumber, readNumber } from "../../lib/money";
import { byName } from "../../lib/sort";
import { unitOf } from "./SecurityDialog";

/** The prices of one day, for the securities that are held, or for one of them. An empty field changes nothing. */
export function PricesDialog({ day, only }: { day: string; only?: Security }) {
  const close = useClose();
  const { data: securities } = useSuspenseQuery(securitiesQuery);
  const { data: portfolio } = useSuspenseQuery(portfolioQuery(day, null));
  const held = new Set(portfolio.holdings.map(({ security_id }) => security_id));
  const listed = (only ? [only] : securities.filter(({ id, is_active }) => held.has(id) || (held.size === 0 && is_active))).sort(byName);
  const known = useSuspenseQueries({ queries: listed.map(({ id }) => pricesQuery(id)) }).map(({ data }) => data);
  const form = useForm<Record<string, string>, { date: string; prices: { security_id: number; price: string }[] }, null>({
    initial: { date: formatDay(day), ...Object.fromEntries(listed.map(({ id }) => [String(id), ""])) },
    read: (typed) => {
      const errors: Record<string, string> = {};
      const date = readDay(typed.date ?? "");
      if (date === null) errors.date = "Enter a date as day/month/year, for example 05/01/2026.";
      const prices = listed.flatMap(({ id }) => {
        const text = typed[String(id)] ?? "";
        if (text.trim() === "") return [];
        const reading = readNumber(text, "a price");
        if ("problem" in reading) {
          errors[String(id)] = reading.problem;
          return [];
        }
        return [{ security_id: id, price: reading.number }];
      });
      if (date === null || Object.keys(errors).length > 0) return { errors };
      if (prices.length === 0) return { errors: { [String(listed[0]?.id ?? "date")]: "Type at least one price." } };
      return { fields: { date, prices } };
    },
    send: savePrices,
    onSaved: () => {
      close();
      notify("The prices were saved.");
    },
  });
  const { text } = form;
  return (
    <FormDialog title="Enter prices" form={form} className="w-160">
      <div className="w-40">
        <DateField label="Prices of" {...text("date")} />
      </div>
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-slate-200 text-left text-slate-600">
            <th className="py-1 font-medium">Security</th>
            <th className="py-1 text-right font-medium">Newest known price</th>
            <th className="w-44 py-1 pl-4 font-medium">New price</th>
          </tr>
        </thead>
        <tbody>
          {listed.map((security, index) => {
            const newest = known[index]?.[0];
            const { error, value, onChange } = text(String(security.id));
            return (
              <tr key={security.id} className="border-b border-slate-100 align-top">
                <td className="py-1.5">
                  <bdi>{security.name}</bdi>
                  <span className="block text-xs text-slate-600">{unitOf(security)}</span>
                </td>
                <td className="py-1.5 text-right tabular-nums">
                  {newest && (
                    <>
                      {formatNumber(newest.price)}
                      <span className="block text-xs text-slate-600">{formatDay(newest.date)}</span>
                    </>
                  )}
                </td>
                <td className="py-1 pl-4">
                  <OneLine
                    aria-label={`New price of ${security.name}`}
                    aria-invalid={error !== undefined}
                    inputMode="decimal"
                    autoFocus={index === 0}
                    className={cn("text-right tabular-nums")}
                    value={value}
                    onChange={onChange}
                  />
                  {error && <p className="mt-0.5 text-sm text-red-700">{error}</p>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="text-sm text-slate-600">
        Type each price as it is quoted. A price replaces an earlier one of the same day, and an empty field changes nothing.
      </p>
    </FormDialog>
  );
}
