import { Check, CheckCheck } from "lucide-react";
import type { EntryText, Row } from "../../api/client";
import { Money } from "../../components/Money";
import { formatDay, today } from "../../lib/dates";
import { formatDateTime } from "../../lib/format";
import { cn } from "../../lib/cn";
import { formatMoney, formatNumber, isNegative, isZero, negate } from "../../lib/money";
import { describeRate } from "../../lib/rates";
import { actionName } from "../investments/trade";
import type { ColumnId } from "./columns";
import { isSplit, ownLine } from "./entry";
import { type Sides, withoutBrackets } from "./sides";

/** Whether the entry was seen on a statement of the bank, and whether that statement is completed. */
export function StatusMark({ status }: { status: Row["clear_status"] }) {
  if (status === "none") return null;
  const [name, Icon] = status === "cleared" ? ["Cleared", Check] : ["Reconciled", CheckCheck];
  return (
    <span title={name} className="flex h-full items-center">
      <Icon aria-hidden="true" className={cn("size-4", status === "cleared" ? "text-slate-600" : "text-emerald-700")} />
      <span className="sr-only">{name}</span>
    </span>
  );
}

const LEAVING: readonly string[] = ["sell", "shares_out"];

/** How many shares come into the account that the user sees, or leave it. For a split, the ratio. */
function sharesOf({ kind, trade }: Row, account: number | undefined): string {
  if (!trade) return "";
  if (trade.split_new !== null) return `${trade.split_new} : ${trade.split_old ?? 1}`;
  if (trade.quantity === null) return "";
  const isLeaving = LEAVING.includes(kind) || (kind === "share_transfer" && trade.account_id === account);
  return `${isLeaving ? "-" : ""}${formatNumber(trade.quantity)}`;
}

/**
 * What the money was for or where it went, as this row sees it: "Food: Groceries", "[Bank B]", or "Split". Of an
 * investment transaction, it is the other account. Outside of the investment account, it also says what was done.
 */
export function sideOf(row: Row, sides: Sides, account?: number): string {
  if (row.kind === "opening_balance") return "Opening balance";
  if (row.kind === "valuation") return "Stated value";
  if (row.trade) {
    const { account_id, to_account_id, cash_account_id, fee_account_id, category_id } = row.trade;
    const nameOf = (id: number | null) => sides.name({ category_id: null, account_id: id });
    if (account !== undefined && [account_id, to_account_id].includes(account)) {
      if (category_id !== null) return sides.name({ category_id, account_id: null });
      if (to_account_id !== null) return nameOf(to_account_id === account ? account_id : to_account_id);
      return cash_account_id === account ? "" : nameOf(cash_account_id);
    }
    const shares = row.kind === "split" ? "" : sharesOf(row, undefined).replace("-", "");
    const isFee = account !== undefined && account === fee_account_id && account !== cash_account_id;
    return [isFee && "Commission:", actionName(row.kind), shares, nameOf(account_id)].filter(Boolean).join(" ");
  }
  if (row.line !== null) return sides.name({ category_id: null, account_id: row.entered_in });
  const [only, another] = row.lines;
  return only && !another ? sides.name(only) : "Split";
}

/** A text that can be longer than its cell. */
const Text = ({ children }: { children: string | null | undefined }) =>
  children ? <bdi title={children}>{children}</bdi> : null;

/** The rate that says the most about an entry, and always whether its value in the base currency is unknown. */
function Rate({ row: { rate, rate_is_missing } }: { row: Row }) {
  const known = rate && describeRate(rate);
  if (rate_is_missing) {
    const title = `Without an exchange rate, the value in the base currency is unknown. ${known ?? ""}`.trim();
    return <span title={title} className="text-amber-800">missing</span>;
  }
  return rate && <span title={known ?? ""} className={cn(rate.is_old && "text-amber-800")}>{rate.rate}</span>;
}

/** What a cell shows of an existing entry. */
export function Shown({ row, column, sides, account }: {
  row: Row; column: ColumnId; sides: Sides;
  /** Whose register it is. */
  account?: number;
}) {
  const { amount, balance, trade } = row;
  switch (column) {
    case "date":
      return formatDay(row.date);
    case "reference":
      return <Text>{row.reference}</Text>;
    case "payee":
      return <Text>{trade ? trade.security : row.payee}</Text>;
    case "action":
      return trade ? actionName(row.kind) : null;
    case "quantity":
      return sharesOf(row, account);
    case "price":
      return trade?.price && formatNumber(trade.price);
    case "commission":
      return trade && !isZero(trade.commission) && formatMoney(trade.commission);
    case "category":
      return <Text>{sideOf(row, sides, account)}</Text>;
    case "transfer_account":
      return <Text>{withoutBrackets(sideOf(row, sides, account))}</Text>;
    case "comment":
      return <Text>{ownLine(row)?.comment ?? row.comment}</Text>;
    case "outgoing":
      if (trade && isZero(amount)) return null; // it does not touch the cash of this account
      return isNegative(amount) ? formatMoney(negate(amount)) : null;
    case "incoming":
      return isNegative(amount) || (trade && isZero(amount)) ? null : formatMoney(amount);
    case "currency":
      return row.original_currency === null || row.original_amount === null ? row.currency_code : (
        <Text>{`${row.original_currency} ${formatMoney(isNegative(row.original_amount) ? negate(row.original_amount) : row.original_amount)}`}</Text>
      );
    case "exchange_rate":
      return <Rate row={row} />;
    case "clear_status":
      return <StatusMark status={row.clear_status} />;
    case "balance":
      if (balance === null) return null;
      return row.date > today() ? (
        <span title="Projected, with the entries up to this date">
          <Money amount={balance} className="italic" />
        </span>
      ) : (
        <Money amount={balance} />
      );
    case "account":
      return <Text>{withoutBrackets(sides.name({ category_id: null, account_id: row.entered_in }))}</Text>;
    case "deleted_at":
      return row.deleted_at && formatDateTime(row.deleted_at);
  }
}

/** A few words that let the user recognize an entry: 05/01/2026, Corner Shop, 50.00 */
export const describe = ({ date, payee, outgoing, incoming }: EntryText) =>
  [date, payee.trim(), outgoing.trim() || incoming.trim()].filter((part) => part !== "").join(", ");

export function describeRow(row: Row): string {
  const { date, payee, amount, trade, stated_value } = row;
  if (stated_value !== null) return `${formatDay(date)}, stated value, ${formatMoney(stated_value)}`;
  const money = trade && isZero(amount) ? "" : formatMoney(isNegative(amount) ? negate(amount) : amount);
  const action = trade && [actionName(row.kind), sharesOf(row, undefined).replace("-", ""), trade.security];
  return [formatDay(date), action ? action.filter(Boolean).join(" ") : payee, money].filter(Boolean).join(", ");
}

/** What was typed for a new entry, while the keyboard is in another row. */
export function typedText(entry: EntryText, column: ColumnId): string {
  switch (column) {
    case "date":
    case "reference":
    case "payee":
    case "comment":
    case "outgoing":
    case "incoming":
      return entry[column];
    case "category":
      return isSplit(entry) ? "Split" : (entry.lines[0]?.text ?? "");
    case "transfer_account":
      return isSplit(entry) ? "" : withoutBrackets(entry.lines[0]?.text ?? "");
    default:
      return "";
  }
}
