import { keepPreviousData, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import type { Performance } from "../../api/client";
import { performanceQuery, securitiesQuery } from "../../api/queries";
import { DateInput } from "../../components/DateInput";
import { SELECT } from "../../components/inputs";
import { BODY_ROW, CELL, HEAD, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay, readDay, today } from "../../lib/dates";
import { Frame, Known, Reasons, useBrokers } from "./Frame";

type Return = Performance["returns"][number];
const AMOUNT = cn(HEAD, "text-right");
const PARTS = [
  { id: "realized", name: "Realized", note: "Gain of sold shares, after commissions" },
  { id: "unrealized", name: "Unrealized", note: "Gain of the shares that are held at the end" },
  { id: "dividends", name: "Dividends", note: "Before tax" },
  { id: "interest", name: "Interest", note: "Before tax" },
  { id: "fees", name: "Fees", note: "Without commissions" },
  { id: "tax_withheld", name: "Tax withheld", note: "By the broker" },
] as const;

const PERIODS = [
  { id: "all", name: "Since the beginning" },
  { id: "year", name: "This year" },
  { id: "last", name: "Last year" },
  { id: "twelve", name: "The last 12 months" },
  { id: "own", name: "Other dates" },
] as const;
type Period = (typeof PERIODS)[number]["id"];

/** Its first and last day. */
function daysOf(period: Period, now: string): [string | null, string] {
  const year = Number.parseInt(now.slice(0, 4), 10);
  switch (period) {
    case "year":
      return [`${year}-01-01`, now];
    case "last":
      return [`${year - 1}-01-01`, `${year - 1}-12-31`];
    case "twelve":
      // The day after the same one a year ago. On 29 February, that is 1 March.
      return [new Date(Date.UTC(year - 1, Number.parseInt(now.slice(5, 7), 10) - 1, Number.parseInt(now.slice(8), 10) + 1)).toISOString().slice(0, 10), now];
    default:
      return [null, now];
  }
}

const percent = (text: string | null) => (text === null ? null : `${text} %`);

function ReturnRow({ one, name, isTotal }: { one: Return; name: string; isTotal: boolean }) {
  return (
    <tr className={cn(BODY_ROW, isTotal && "border-t-2 border-slate-300 font-semibold")}>
      <td className={CELL}><bdi>{name}</bdi></td>
      <td className={cn(CELL, NUMBER, "max-lg:hidden")}><Known amount={one.start_value} /></td>
      <td className={cn(CELL, NUMBER, "max-md:hidden")}><Known amount={one.deposits} /></td>
      <td className={cn(CELL, NUMBER, "max-md:hidden")}><Known amount={one.withdrawals} /></td>
      <td className={cn(CELL, NUMBER)}><Known amount={one.end_value} /></td>
      <td className={cn(CELL, NUMBER)}><Known amount={one.gain} /></td>
      <td className={cn(CELL, NUMBER)}>{percent(one.period_return) ?? <span className="text-slate-500">unknown</span>}</td>
      <td className={cn(CELL, NUMBER)}>
        {percent(one.annual_return) ?? <span className="font-normal text-slate-500">{one.missing.length === 0 && one.days < 365 ? "less than a year" : "unknown"}</span>}
      </td>
    </tr>
  );
}

/** What the investments have earned, and the return on the money that was in them. */
export function PerformancePage() {
  const brokers = useBrokers();
  const { chosen, nameOf } = brokers;
  const { data: securities } = useSuspenseQuery(securitiesQuery);
  const [period, setPeriod] = useState<Period>("all");
  const [own, setOwn] = useState({ from: "", to: formatDay(today()) });
  const [from, to] = period === "own" ? [readDay(own.from), readDay(own.to)] : daysOf(period, today());
  const isReady = to !== null && (period !== "own" || own.from.trim() === "" || from !== null) && (from === null || from <= to);
  const { data, error } = useQuery({
    ...performanceQuery(from, to ?? today(), chosen?.id ?? null), enabled: isReady && brokers.brokers.length > 0, placeholderData: keepPreviousData,
  });
  if (error) throw error;
  const securityName = (id: number | null) =>
    id === null ? "Interest and fees of the account" : (securities.find((one) => one.id === id)?.name ?? "");
  const hasAccounts = brokers.brokers.length > 1 && chosen === undefined;
  const missing = [...new Set(data?.returns.flatMap((one) => one.missing))];
  const notes = [...new Set(data?.returns.flatMap((one) => one.notes))];
  const base = data?.base_currency ?? "";

  return (
    <Frame
      title="Performance"
      brokers={brokers}
      actions={
        <>
          <select
            aria-label="Period"
            className={cn(SELECT, "w-auto")}
            value={period}
            onChange={(event) => {
              setPeriod(event.target.value as Period);
            }}
          >
            {PERIODS.map(({ id, name }) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
          {period === "own" &&
            (["from", "to"] as const).map((side) => (
              <DateInput
                key={side}
                aria-label={side === "from" ? "First day" : "Last day"}
                aria-invalid={!isReady}
                className="w-28"
                value={own[side]}
                onChange={(text) => {
                  setOwn((old) => ({ ...old, [side]: text }));
                }}
              />
            ))}
        </>
      }
    >
      {!isReady && (
        <p className="mb-3 text-amber-800">Type the first and the last day. Without a first day, everything up to the last one is counted.</p>
      )}
      {data && (
        <>
          <Reasons title="There is not enough data for some of the results." reasons={missing}>
            <p className="mt-1">
              Prices can be typed on the page Holdings, and exchange rates in the{" "}
              <Link to="/settings" className="underline">settings</Link>.
            </p>
          </Reasons>
          <h2 className="mb-1 text-base font-semibold">Return, in {base}</h2>
          <p className="mb-2 max-w-3xl text-sm text-slate-600">
            {data.date_from === null ? "From the first transaction" : `From ${formatDay(data.date_from)}`} to {formatDay(data.date_to)}.
          </p>
          <table className={TABLE}>
            <thead>
              <tr>
                <th className={HEAD}>Account</th>
                <th className={cn(AMOUNT, "w-32 max-lg:hidden")}>Value before</th>
                <th className={cn(AMOUNT, "w-32 max-md:hidden")}>Deposits</th>
                <th className={cn(AMOUNT, "w-32 max-md:hidden")}>Withdrawals</th>
                <th className={cn(AMOUNT, "w-32")}>Value after</th>
                <th className={cn(AMOUNT, "w-32")}>Gain</th>
                <th className={cn(AMOUNT, "w-32")}>In the period</th>
                <th className={cn(AMOUNT, "w-34")}>Yearly return</th>
              </tr>
            </thead>
            <tbody>
              {data.returns.map((one) => (
                <ReturnRow
                  key={one.account_id ?? "all"}
                  one={one}
                  name={one.account_id === null ? "All accounts together" : nameOf(one.account_id)}
                  isTotal={one.account_id === null}
                />
              ))}
            </tbody>
          </table>
          <div className="mt-2 max-w-3xl text-sm text-slate-600">
            <p>
              Method: <strong className="font-medium">money-weighted return</strong> (internal rate of return, IRR). It is
              the steady yearly rate that would turn your deposits, minus your withdrawals, into the value at the end. It
              therefore depends on when you paid money in, unlike the figures that funds publish. The yearly return is
              only shown from 365 days on.
            </p>
            {notes.map((note) => (
              <p key={note} className="mt-1">{note}</p>
            ))}
          </div>
          <h2 className="mt-6 mb-2 text-base font-semibold">What it consists of</h2>
          {data.securities.length === 0 ? (
            <p className="text-slate-600">Nothing was earned in this period.</p>
          ) : (
            <table className={TABLE}>
              <thead>
                <tr>
                  <th className={HEAD}>Security</th>
                  {hasAccounts && <th className={cn(HEAD, "w-[14%] max-md:hidden")}>Account</th>}
                  <th className={cn(HEAD, "w-21")}>Currency</th>
                  {PARTS.map(({ id, name, note }) => (
                    <th key={id} title={note} className={cn(AMOUNT, "w-30")}>{name}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.securities.map((one) => (
                  <tr key={`${one.account_id}:${one.security_id ?? ""}`} className={BODY_ROW}>
                    <td className={CELL}><bdi>{securityName(one.security_id)}</bdi></td>
                    {hasAccounts && <td className={cn(CELL, "max-md:hidden")}><bdi>{nameOf(one.account_id)}</bdi></td>}
                    <td className={CELL}>{one.currency_code}</td>
                    {PARTS.map(({ id }) => (
                      <td key={id} className={cn(CELL, NUMBER)}><Known amount={one.earned[id]} /></td>
                    ))}
                  </tr>
                ))}
              </tbody>
              <tfoot className="border-t-2 border-slate-300 font-semibold">
                <tr>
                  <th scope="row" className="px-2 py-1 text-left">Total in {base}</th>
                  {hasAccounts && <td className="max-md:hidden" />}
                  <td />
                  {PARTS.map(({ id }) => (
                    <td key={id} className={cn(CELL, NUMBER)}><Known amount={data.total[id]} /></td>
                  ))}
                </tr>
              </tfoot>
            </table>
          )}
          <p className="mt-2 max-w-3xl text-sm text-slate-600">
            Commissions of <Known amount={data.total.commissions} currency={base} /> are already inside the gains. The unrealized
            gain is the whole gain of the shares that are held on the last day, also from before the period.
            {data.total.realized_currency_effect !== null && data.securities.some(({ currency_code }) => currency_code !== base) && (
              <>
                {" "}Of the realized gain, <Known amount={data.total.realized_price_effect} /> come from prices, and{" "}
                <Known amount={data.total.realized_currency_effect} /> from exchange rates.
              </>
            )}
          </p>
        </>
      )}
    </Frame>
  );
}
