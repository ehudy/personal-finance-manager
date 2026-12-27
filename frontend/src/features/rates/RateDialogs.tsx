import { useSuspenseQuery } from "@tanstack/react-query";
import { downloadRates, saveRate, type StoredRate } from "../../api/client";
import { currenciesQuery } from "../../api/queries";
import { useClose } from "../../components/dialogs";
import { DateField, SelectField, TextField } from "../../components/fields";
import { FormDialog } from "../../components/FormDialog";
import { notify } from "../../components/Notices";
import { type Errors, useForm } from "../../components/useForm";
import { formatDay, readDay, today } from "../../lib/dates";
import { type Pair, readRate } from "../../lib/rates";

const NO_DATE = "Enter a date as day/month/year, for example 05/01/2026.";
const priceOf = ([from, to]: Pair) => `1 ${from} in ${to}`;

/** Stores a typed rate, or corrects the given one. Afterwards, that one counts as typed too. */
export function RateDialog({ rate }: { rate?: StoredRate }) {
  const close = useClose();
  const { data: currencies } = useSuspenseQuery(currenciesQuery);
  const codes = currencies.map(({ code }) => code);
  const pairs = codes.flatMap((to, index) => codes.slice(index + 1).map((from): Pair => [from, to]));
  const form = useForm({
    initial: {
      from_currency: rate ? `${rate.from_currency}/${rate.to_currency}` : (pairs[0] ?? []).join("/"),
      date: formatDay(rate?.date ?? today()),
      rate: rate?.rate ?? "",
    },
    read: (typed) => {
      const [day, reading] = [readDay(typed.date), readRate(typed.rate)];
      const errors: Errors = {
        ...(day === null && { date: NO_DATE }), ...("problem" in reading && { rate: reading.problem }),
      };
      if (day === null || "problem" in reading) return { errors };
      const [from_currency = "", to_currency = ""] = typed.from_currency.split("/");
      return { fields: { from_currency, to_currency, date: day, rate: reading.rate } };
    },
    send: saveRate,
    onSaved: () => {
      close();
      notify("The rate was stored.");
    },
  });
  const { text, values } = form;
  return (
    <FormDialog title={rate ? "Change the rate" : "New rate"} form={form}>
      {rate ? (
        <p>
          {priceOf([rate.from_currency, rate.to_currency])} on {formatDay(rate.date)}
        </p>
      ) : (
        <>
          <SelectField
            label="Currencies"
            {...text("from_currency")}
            options={pairs.map((pair) => ({ value: pair.join("/"), label: priceOf(pair) }))}
          />
          <DateField label="Date" {...text("date")} hint="A rate that is already stored for this day is replaced." />
        </>
      )}
      <TextField label={`Rate, 1 ${values.from_currency.replace("/", " in ")}`} {...text("rate")} />
      <p className="text-sm text-slate-500">Entries that already used another rate keep it.</p>
    </FormDialog>
  );
}

/** Gets the rates of some days from the internet, but only when the user asks for it. */
export function DownloadDialog({ from = today(), to = today() }: { from?: string; to?: string }) {
  const close = useClose();
  const form = useForm({
    initial: { date_from: formatDay(from), date_to: formatDay(to) },
    read: (typed) => {
      const [date_from, date_to] = [readDay(typed.date_from), readDay(typed.date_to)];
      const errors: Errors = {
        ...(date_from === null && { date_from: NO_DATE }), ...(date_to === null && { date_to: NO_DATE }),
        ...(date_from !== null && date_to !== null && date_from > date_to && { date_to: "This is before the first day." }),
      };
      return date_from === null || date_to === null || date_from > date_to ? { errors } : { fields: { date_from, date_to } };
    },
    send: downloadRates,
    onSaved: ({ added, kept }) => {
      close();
      const news = added === 0 ? "There are no new rates for these days." : added === 1 ? "1 rate was stored." : `${added} rates were stored.`;
      notify(kept === 0 ? news : `${news} ${kept === 1 ? "1 rate that you typed was" : `${kept} rates that you typed were`} kept.`);
    },
  });
  const { text } = form;
  return (
    <FormDialog title="Get rates from the internet" submitLabel="Get rates" form={form}>
      <div className="grid grid-cols-2 gap-3">
        <DateField label="From" {...text("date_from")} />
        <DateField label="To" {...text("date_to")} />
      </div>
      <p className="text-slate-600">
        The Bank of Israel publishes them on its working days. It is asked only for these days and for the currencies
        that the application knows. Nothing about you or your data is sent. Rates that you typed are never replaced.
      </p>
    </FormDialog>
  );
}
