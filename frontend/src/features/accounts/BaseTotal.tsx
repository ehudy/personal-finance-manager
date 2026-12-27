import { TriangleAlert } from "lucide-react";
import type { Account } from "../../api/client";
import { Estimate } from "../../components/Estimate";
import { Money } from "../../components/Money";
import { Tooltip } from "../../components/Tooltip";
import { formatDay } from "../../lib/dates";
import { add } from "../../lib/money";
import { quoted } from "../../lib/names";
import { describeRate } from "../../lib/rates";
import { doubtAbout } from "./values";

/** A sign that something about an amount has to be known. Its text appears with the mouse, and is read aloud. */
export function Warning({ text }: { text: string }) {
  return (
    <Tooltip text={text}>
      <TriangleAlert role="img" aria-label={text} className="mr-1 inline size-3.5 shrink-0 align-[-2px] text-amber-700" />
    </Tooltip>
  );
}

const oldRate = (day: string | null) => `Calculated with an old exchange rate, of ${formatDay(day ?? "")}.`;

/** What is wrong with a sum of balances in the base currency: accounts are missing in it, or it uses old rates. */
function warningFor(accounts: readonly Account[]): string | null {
  const missing = accounts.filter(({ base_balance }) => base_balance === null);
  if (missing.length > 0) {
    const names = missing.map(({ name, currency_code }) => `${quoted(name)} (${currency_code})`).join(", ");
    return `Not complete. There is no exchange rate for ${names}.`;
  }
  const doubtful = accounts.filter((account) => doubtAbout(account) !== null);
  if (doubtful.length > 0) return `Partly estimated: ${doubtful.map(({ name }) => quoted(name)).join(", ")}. The page of the account says why.`;
  const days = accounts.flatMap(({ base_rate }) => (base_rate?.is_old ? [base_rate.date ?? ""] : []));
  return days.length === 0 ? null : oldRate(days.sort()[0] ?? null);
}

/** The sum of balances in the base currency. A balance without a rate is not in it, which is always said. */
export function BaseTotal({ accounts, base }: { accounts: readonly Account[]; base: string }) {
  const known = accounts.flatMap(({ base_balance }) => (base_balance === null ? [] : [base_balance]));
  const warning = warningFor(accounts);
  return (
    <span className="whitespace-nowrap">
      {warning && <Warning text={warning} />}
      {known.length === 0 && accounts.length > 0 ? "unknown" : <Money amount={add(known)} currency={base} />}
    </span>
  );
}

/** The balance of one account in the base currency, and the rate for it. */
export function BaseBalance({ account, base }: { account: Account; base: string }) {
  const { base_balance, base_rate } = account;
  const doubt = doubtAbout(account);
  if (base_balance === null) return <span className="text-amber-800">no rate</span>;
  return (
    <span className="whitespace-nowrap" title={base_rate ? describeRate(base_rate) : undefined}>
      {base_rate?.is_old && <Warning text={oldRate(base_rate.date)} />}
      {doubt !== null && <Estimate why={doubt} />}
      <Money amount={base_balance} currency={base} />
    </span>
  );
}
