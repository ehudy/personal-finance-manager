import { keepPreviousData, useQuery, useSuspenseQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, CircleDollarSign } from "lucide-react";
import { Fragment, useState } from "react";
import { Link } from "react-router";
import type { Holding } from "../../api/client";
import { portfolioQuery, securitiesQuery } from "../../api/queries";
import { Button } from "../../components/Button";
import { useDialogs } from "../../components/dialogs";
import { DateInput } from "../../components/DateInput";
import { sortedByText, SortHead, useOrder } from "../../components/SortHead";
import { BODY_ROW, CELL, HEAD, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay, readDay, today } from "../../lib/dates";
import { formatNumber } from "../../lib/money";
import { describeRate } from "../../lib/rates";
import { Warning } from "../accounts/BaseTotal";
import { Frame, Known, Reasons, useBrokers } from "./Frame";
import { PricesDialog } from "./PricesDialog";

type Column = "security" | "account";
const AMOUNT = cn(HEAD, "text-right");

/** The purchases that the shares are left from. */
function Lots({ holding, columns }: { holding: Holding; columns: number }) {
  return (
    <tr className="border-b border-slate-100 bg-slate-50">
      <td colSpan={columns} className="px-8 py-1.5">
        <table className="text-sm">
          <thead>
            <tr className="text-slate-600">
              {["Bought on", "Shares", "Cost", "Value", "Gain"].map((name, index) => (
                <th key={name} className={cn("pr-8 pb-0.5 font-medium", index === 0 ? "text-left" : "text-right")}>
                  {name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {holding.lots.map((lot, index) => (
              <tr key={index}>
                <td className="pr-8 tabular-nums">{formatDay(lot.acquired_on)}</td>
                <td className={cn("pr-8", NUMBER)}>{formatNumber(lot.quantity)}</td>
                <td className={cn("pr-8", NUMBER)}><Known amount={lot.cost} /></td>
                <td className={cn("pr-8", NUMBER)}><Known amount={lot.value} /></td>
                <td className={cn("pr-8", NUMBER)}><Known amount={lot.gain} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-1 text-slate-600">
          {holding.in_base && holding.rate && (
            <>
              The gain of <Known amount={holding.in_base.gain} /> in the base currency: <Known amount={holding.in_base.price_effect} />{" "}
              from the price, and <Known amount={holding.in_base.currency_effect} /> from the exchange rate ({describeRate(holding.rate)}).
            </>
          )}
        </p>
      </td>
    </tr>
  );
}

function HoldingRow({ holding, name, symbol, account, base, isOpen, onToggle }: {
  holding: Holding; name: string; symbol: string | null; account: string | null; base: string | null; isOpen: boolean; onToggle: () => void;
}) {
  const { currency_code: currency, price, price_date } = holding;
  const Arrow = isOpen ? ChevronDown : ChevronRight;
  const columns = 7 + (account === null ? 0 : 1) + (base === null ? 0 : 1);
  return (
    <Fragment>
      <tr className={BODY_ROW}>
        <td className={CELL}>
          <button type="button" aria-expanded={isOpen} className="flex w-full items-start gap-1 text-left" onClick={onToggle}>
            <Arrow aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-slate-500" />
            <span className="min-w-0 break-words">
              <bdi>{name}</bdi>
              {symbol !== null && <bdi className="ml-2 text-slate-500">{symbol}</bdi>}
            </span>
          </button>
        </td>
        {account !== null && (
          <td className={cn(CELL, "max-md:hidden")}>
            <Link to={`/accounts/${holding.account_id}`} className="text-accent hover:underline">
              <bdi>{account}</bdi>
            </Link>
          </td>
        )}
        <td className={cn(CELL, NUMBER)}>{formatNumber(holding.quantity)}</td>
        <td className={cn(CELL, NUMBER)}>
          {price === null || price_date === null ? (
            <span className="text-amber-800">no price</span>
          ) : (
            <span title={`Of ${formatDay(price_date)}`}>
              {holding.price_is_old && <Warning text={`This price is old, of ${formatDay(price_date)}.`} />}
              {formatNumber(price)}
            </span>
          )}
        </td>
        <td className={cn(CELL, NUMBER, "max-lg:hidden")}>
          <span title={`${formatNumber(holding.cost_per_share)} for each share`}>
            <Known amount={holding.cost} currency={currency} />
          </span>
        </td>
        <td className={cn(CELL, NUMBER)}><Known amount={holding.value} currency={currency} /></td>
        <td className={cn(CELL, NUMBER)}><Known amount={holding.gain} currency={currency} /></td>
        <td className={cn(CELL, NUMBER, "max-lg:hidden")}>{holding.gain_percent !== null && `${holding.gain_percent} %`}</td>
        {base !== null && (
          <td className={cn(CELL, NUMBER, "max-md:hidden")}><Known amount={holding.value_in_base} currency={base} /></td>
        )}
      </tr>
      {isOpen && <Lots holding={holding} columns={columns} />}
    </Fragment>
  );
}

/** What the household holds on a day, what it has cost, and what it is worth. */
export function HoldingsPage() {
  const brokers = useBrokers();
  const { chosen, nameOf } = brokers;
  const { data: securities } = useSuspenseQuery(securitiesQuery);
  const dialogs = useDialogs();
  const [typedDay, setTypedDay] = useState(formatDay(today()));
  const [lastDay, setLastDay] = useState(today());
  const day = readDay(typedDay) ?? lastDay;
  const { data, error } = useQuery({ ...portfolioQuery(day, chosen?.id ?? null), placeholderData: keepPreviousData });
  const { order, sortBy } = useOrder<Column>();
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  if (error) throw error;

  const securityOf = (id: number) => securities.find((one) => one.id === id);
  const hasAccounts = brokers.brokers.length > 1 && chosen === undefined;
  const isForeign = data?.holdings.some(({ currency_code }) => currency_code !== data.base_currency) ?? false;
  const shown = sortedByText(data?.holdings ?? [], order, (holding, column) =>
    column === "security" ? (securityOf(holding.security_id)?.name ?? "") : nameOf(holding.account_id));
  const base = data?.base_currency ?? "";

  return (
    <Frame
      title="Holdings"
      brokers={brokers}
      actions={
        <>
          <label className="flex items-center gap-2 text-sm text-slate-600">
            On
            <DateInput
              aria-invalid={readDay(typedDay) === null}
              className="w-28"
              value={typedDay}
              onChange={(text) => {
                setTypedDay(text);
                const read = readDay(text);
                if (read !== null) setLastDay(read);
              }}
            />
          </label>
          {securities.length > 0 && (
            <Button
              onClick={() => {
                dialogs.open(<PricesDialog day={day} />);
              }}
            >
              <CircleDollarSign aria-hidden="true" />
              Prices
            </Button>
          )}
        </>
      }
    >
      {data && (
        <>
          <Reasons title="Some values are unknown, so the totals are missing." reasons={data.missing}>
            <p className="mt-1">
              Missing prices can be typed here, and missing exchange rates in the{" "}
              <Link to="/settings" className="underline">settings</Link>.
            </p>
          </Reasons>
          <Reasons title="Some prices are old. The values are only estimates." reasons={data.old_prices} />
          <dl className="mb-4 flex flex-wrap gap-x-10 gap-y-2 rounded-md border border-slate-200 bg-slate-50 px-4 py-2.5">
            {[
              { name: "Value of the securities", amount: data.total_value },
              { name: "Their cost", amount: data.total_cost },
              { name: "Unrealized gain", amount: data.total_gain },
            ].map(({ name, amount }) => (
              <div key={name}>
                <dt className="text-xs text-slate-600">{name}</dt>
                <dd className="text-xl font-semibold"><Known amount={amount} currency={base} /></dd>
              </div>
            ))}
          </dl>
          {data.holdings.length === 0 ? (
            <p className="text-slate-600">No securities were held on {formatDay(data.date)}.</p>
          ) : (
            <table className={TABLE}>
              <thead>
                <tr>
                  <SortHead column="security" order={order} onSort={sortBy}>Security</SortHead>
                  {hasAccounts && <SortHead column="account" order={order} onSort={sortBy} className="w-[14%] max-md:hidden">Account</SortHead>}
                  <th className={cn(AMOUNT, "w-20")}>Shares</th>
                  <th className={cn(AMOUNT, "w-22")}>Price</th>
                  <th className={cn(AMOUNT, "w-30 max-lg:hidden")}>Cost</th>
                  <th className={cn(AMOUNT, "w-32")}>Value</th>
                  <th className={cn(AMOUNT, "w-30")}>Gain</th>
                  <th className={cn(AMOUNT, "w-20 max-lg:hidden")}>Gain %</th>
                  {isForeign && <th className={cn(AMOUNT, "w-32 max-md:hidden")}>Value in {base}</th>}
                </tr>
              </thead>
              <tbody>
                {shown.map((holding) => {
                  const key = `${holding.account_id}:${holding.security_id}`;
                  const security = securityOf(holding.security_id);
                  return (
                    <HoldingRow
                      key={key}
                      holding={holding}
                      name={security?.name ?? ""}
                      symbol={security?.symbol ?? null}
                      account={hasAccounts ? nameOf(holding.account_id) : null}
                      base={isForeign ? base : null}
                      isOpen={open.has(key)}
                      onToggle={() => {
                        setOpen((old) => {
                          const next = new Set(old);
                          if (!next.delete(key)) next.add(key);
                          return next;
                        });
                      }}
                    />
                  );
                })}
              </tbody>
            </table>
          )}
          <h2 className="mt-6 mb-2 text-base font-semibold">Accounts, in {base}</h2>
          <table className={cn(TABLE, "max-w-3xl")}>
            <thead>
              <tr>
                <th className={HEAD}>Account</th>
                <th className={cn(AMOUNT, "w-40")}>Cash</th>
                <th className={cn(AMOUNT, "w-40")}>Securities</th>
                <th className={cn(AMOUNT, "w-40")}>Together</th>
              </tr>
            </thead>
            <tbody>
              {data.accounts.map((account) => (
                <tr key={account.account_id} className={BODY_ROW}>
                  <td className={CELL}>
                    <Link to={`/accounts/${account.account_id}`} className="text-accent hover:underline">
                      <bdi>{nameOf(account.account_id)}</bdi>
                    </Link>
                  </td>
                  <td className={cn(CELL, NUMBER)}><Known amount={account.cash} /></td>
                  <td className={cn(CELL, NUMBER)}><Known amount={account.securities} /></td>
                  <td className={cn(CELL, NUMBER)}><Known amount={account.total} /></td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-2 max-w-3xl text-sm text-slate-600">
            Gain means the value minus the cost, with the commissions of the purchases. Dividends and sold shares are on
            the page Performance. Cash in a linked account belongs to that account, and is not counted here.
          </p>
        </>
      )}
    </Frame>
  );
}
