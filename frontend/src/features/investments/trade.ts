import type { Account, Row, Trade, TradeFields } from "../../api/client";
import type { Errors } from "../../components/useForm";
import { formatDay, readDay } from "../../lib/dates";
import { formatMoney, formatNumber, readMoney, readNumber } from "../../lib/money";
import { readRate, typedRate } from "../../lib/rates";

export type Action = TradeFields["kind"];
export type Method = NonNullable<TradeFields["cost_method"]>;

/** Their names, in the order in which they are offered. The search on the server knows the same names. */
export const ACTIONS: readonly { id: Action; name: string }[] = [
  { id: "buy", name: "Buy" },
  { id: "sell", name: "Sell" },
  { id: "dividend", name: "Dividend" },
  { id: "reinvest", name: "Reinvest dividend" },
  { id: "interest", name: "Interest" },
  { id: "fee", name: "Fee" },
  { id: "shares_in", name: "Add shares" },
  { id: "shares_out", name: "Remove shares" },
  { id: "share_transfer", name: "Transfer shares" },
  { id: "split", name: "Split" },
];
export const actionName = (kind: string) => ACTIONS.find(({ id }) => id === kind)?.name;

export const METHODS: Readonly<Record<Method, { name: string; note: string }>> = {
  fifo: { name: "First in, first out (FIFO)", note: "The shares that were bought first are taken first." },
  lifo: { name: "Last in, first out (LIFO)", note: "The shares that were bought last are taken first." },
  average: {
    name: "Average cost",
    note: "Every share gets the average cost of all that the account holds at this moment. The shares that stay keep this average for good, also if a later sale uses another method.",
  },
  specific: { name: "Chosen purchases", note: "You choose from which purchases the shares are taken." },
};

/** Those that can be the usual one of an account. */
export const USUAL = ["fifo", "lifo", "average"] as const;

/** What each action needs. `amount` means that it is typed, and does not only follow from quantity and price. */
type Part =
  | "account" | "security" | "to_account" | "quantity" | "price" | "amount" | "commission" | "tax_withheld" | "cost_method"
  | "acquired_on" | "split_new" | "cash_account" | "category" | "total" | "fee_account";
const PARTS: Readonly<Record<Action, readonly Part[]>> = {
  buy: ["account", "security", "quantity", "price", "amount", "commission", "total", "fee_account", "cash_account"],
  sell: [
    "account", "security", "quantity", "price", "amount", "commission", "total", "fee_account", "tax_withheld", "cost_method",
    "cash_account",
  ],
  dividend: ["account", "security", "amount", "tax_withheld", "cash_account"],
  reinvest: ["account", "security", "quantity", "price", "amount", "commission", "total", "tax_withheld", "cash_account"],
  interest: ["account", "security", "amount", "tax_withheld", "category", "cash_account"],
  fee: ["account", "security", "amount", "category", "cash_account"],
  shares_in: ["account", "security", "quantity", "amount", "acquired_on"],
  shares_out: ["account", "security", "quantity", "cost_method"],
  share_transfer: ["account", "security", "to_account", "quantity", "cost_method"],
  split: ["security", "split_new"],
};
export const has = (kind: Action, part: Part) => PARTS[kind].includes(part);

/** Four values of a purchase or sale belong together. One of them follows from the other three. */
export const FIGURES = [
  { id: "quantity", name: "Shares" }, { id: "price", name: "Price" }, { id: "commission", name: "Commission" },
  { id: "total", name: "Total" },
] as const;
export type Figure = (typeof FIGURES)[number]["id"];

/** An investment transaction as it stands in the fields. The numbers of records are text, like in every form. */
export type TypedTrade = Readonly<Record<
  | "date" | "account" | "security" | "security_text" | "to_account" | "quantity" | "price" | "amount" | "commission"
  | "tax_withheld" | "cost_method" | "acquired_on" | "split_new" | "split_old" | "cash_account" | "cash_amount" | "category"
  | "category_text" | "reference" | "comment" | "rate" | "total" | "fee_account" | "fee_amount",
  string
>> & { readonly kind: Action; readonly chooses_again: boolean; readonly calculated: Figure };
/** How many shares are taken from each purchase, by its number. */
export type ChosenLots = Readonly<Record<string, string>>;

export const beginTrade = (kind: Action, accountId: number | null, date: string): TypedTrade => ({
  kind, date, account: String(accountId ?? ""), security: "", security_text: "", to_account: "", quantity: "", price: "",
  amount: "", commission: "", tax_withheld: "", cost_method: "", acquired_on: "", split_new: "", split_old: "", cash_account: "",
  cash_amount: "", category: "", category_text: "", reference: "", comment: "", rate: "", chooses_again: false,
  calculated: "total", total: "", fee_account: "", fee_amount: "",
});

const orEmpty = (amount: string | null) => (amount === null || /^0*\.?0*$/.test(amount) ? "" : formatMoney(amount));
const toWhole = (text: string, places: number) => {
  const [whole = "", decimals = ""] = text.split(".");
  return BigInt(whole + decimals.padEnd(places, "0"));
};
/** Usually, the amount follows from quantity and price, so changing one of them is enough. A broker can round differently. */
function amountOf({ quantity, price, amount }: Trade, kind: Action): string {
  if (!has(kind, "price") || quantity === null || price === null || amount === null) return orEmpty(amount);
  const product = toWhole(quantity, 8) * toWhole(price, 8);
  const follows = [10n ** 14n, 10n ** 16n].some((unit) => (2n * product + unit) / (2n * unit) === toWhole(amount, 2));
  return follows ? "" : formatMoney(amount);
}

/** An existing transaction. `nameOf` knows the names of the categories. */
export function textOfTrade(row: Row, trade: Trade, nameOf: (categoryId: number) => string): TypedTrade {
  const kind = row.kind as Action;
  const id = (number: number | null) => String(number ?? "");
  return {
    kind, date: formatDay(row.date), account: id(trade.account_id), security: id(trade.security_id),
    security_text: trade.security ?? "", to_account: id(trade.to_account_id),
    quantity: trade.quantity === null ? "" : formatNumber(trade.quantity),
    price: trade.price === null ? "" : formatNumber(trade.price), amount: amountOf(trade, kind),
    commission: trade.commission_follows ? "" : orEmpty(trade.commission), calculated: "total", total: "",
    fee_account: id(trade.fee_account_id), fee_amount: orEmpty(trade.fee_amount), tax_withheld: orEmpty(trade.tax_withheld), cost_method: trade.cost_method ?? "",
    acquired_on: trade.acquired_on === null ? "" : formatDay(trade.acquired_on), split_new: id(trade.split_new),
    split_old: id(trade.split_old), cash_account: id(trade.cash_account_id), cash_amount: orEmpty(trade.cash_amount),
    category: id(trade.category_id), category_text: trade.category_id === null ? "" : nameOf(trade.category_id),
    reference: row.reference ?? "", comment: row.comment ?? "", rate: typedRate(row.recorded_rate) ?? "", chooses_again: false,
  };
}

const idOf = (text: string) => (text === "" ? null : Number.parseInt(text, 10));

/** What the server expects, or what is wrong with each field. Fields that do not belong to the action do not count. */
export function readTrade(typed: TypedTrade, lots: ChosenLots = {}): { fields: TradeFields } | { errors: Errors } {
  const { kind } = typed;
  const errors: Record<string, string> = {};
  const calculated = has(kind, "total") ? typed.calculated : "total";
  /** What is calculated is not read, even if something still stands there. */
  const uses = (part: Part) => has(kind, part) && part !== calculated && (part !== "amount" || calculated === "total");

  const amount = (name: "amount" | "commission" | "tax_withheld" | "cash_amount" | "total" | "fee_amount", isUsed: boolean) => {
    if (!isUsed || typed[name].trim() === "") return null;
    const reading = readMoney(typed[name]);
    if ("problem" in reading) errors[name] = reading.problem;
    else if (reading.amount.startsWith("-")) errors[name] = "Type this amount without a minus sign.";
    else return reading.amount;
    return null;
  };
  const number = (name: "quantity" | "price", what: string) => {
    if (!uses(name) || typed[name].trim() === "") return null;
    const reading = readNumber(typed[name], what);
    if ("number" in reading) return reading.number;
    errors[name] = reading.problem;
    return null;
  };
  const whole = (name: "split_new" | "split_old") => {
    if (!uses("split_new")) return null;
    if (/^[1-9]\d{0,5}$/.test(typed[name].trim())) return Number.parseInt(typed[name], 10);
    errors[name] = "Type a whole number.";
    return null;
  };
  const day = readDay(typed.date);
  if (day === null) errors.date = "Enter a date as day/month/year, for example 05/01/2026.";
  const acquired = uses("acquired_on") && typed.acquired_on.trim() !== "" ? readDay(typed.acquired_on) : null;
  if (uses("acquired_on") && typed.acquired_on.trim() !== "" && acquired === null) errors.acquired_on = "This is not a date.";
  if (uses("security") && typed.security === "" && (typed.security_text.trim() !== "" || (kind !== "interest" && kind !== "fee"))) {
    errors.security = typed.security_text.trim() === "" ? "Choose a security." : "There is no such security.";
  }
  if (uses("to_account") && typed.to_account === "") errors.to_account = "Choose the account that receives the shares.";
  if (uses("quantity") && typed.quantity.trim() === "") errors.quantity = "Type the number of shares.";
  const [gross, price] = [amount("amount", uses("amount")), number("price", "a price")];
  const total = amount("total", calculated !== "total");
  if (calculated !== "total") {
    if (total === null && !errors.total) errors.total = "Type the total.";
    if (uses("price") && price === null && !errors.price) errors.price = "Type the price.";
  } else if (uses("amount") && gross === null && price === null && !errors.amount && !errors.price) {
    if (has(kind, "price")) errors.price = "Type the price or the amount.";
    else errors.amount = kind === "shares_in" ? "Type what the shares cost in all." : "Type an amount.";
  }
  if (uses("category") && typed.category === "") errors.category = "Choose a category.";
  const rate = typed.rate.trim() === "" ? null : readRate(typed.rate);
  if (rate && "problem" in rate) errors.rate = rate.problem;
  const chosen = typed.cost_method === "specific" ? Object.entries(lots).filter(([, text]) => text.trim() !== "") : [];
  const taken = chosen.map(([lot, text]) => ({ lot_id: Number.parseInt(lot, 10), reading: readNumber(text, "a number of shares") }));
  const wrong = taken.find(({ reading }) => "problem" in reading);
  if (wrong && "problem" in wrong.reading) errors.quantity = `In the list of purchases: ${wrong.reading.problem}`;

  const quantity = number("quantity", "a number of shares");
  const [commission, tax_withheld] = [amount("commission", uses("commission")), amount("tax_withheld", uses("tax_withheld"))];
  const cash_amount = amount("cash_amount", uses("cash_account"));
  const hasFeeAccount = uses("fee_account") && typed.fee_account !== "";
  const fee_amount = amount("fee_amount", hasFeeAccount);
  const [split_new, split_old] = [whole("split_new"), whole("split_old")];
  if (day === null || Object.keys(errors).length > 0) return { errors };
  return {
    fields: {
      kind, date: day, account_id: uses("account") ? idOf(typed.account) : null, security_id: idOf(typed.security),
      to_account_id: uses("to_account") ? idOf(typed.to_account) : null, quantity, price, amount: gross,
      commission: commission ?? "0.00", total, calculated: calculated === "total" ? null : calculated,
      fee_account_id: hasFeeAccount ? idOf(typed.fee_account) : null, fee_amount, tax_withheld: tax_withheld ?? "0.00",
      cost_method: uses("cost_method") && typed.cost_method !== "" ? (typed.cost_method as Method) : null,
      lots: taken.flatMap(({ lot_id, reading }) => ("number" in reading ? [{ lot_id, quantity: reading.number }] : [])),
      chooses_again: typed.chooses_again, acquired_on: acquired, split_new, split_old,
      cash_account_id: uses("cash_account") ? idOf(typed.cash_account) : null, cash_amount,
      category_id: uses("category") ? idOf(typed.category) : null, reference: typed.reference, comment: typed.comment,
      rate: rate && "rate" in rate ? rate.rate : null,
    },
  };
}

/** Nothing was typed into a new transaction yet. */
export const isUntouched = (typed: TypedTrade) =>
  Object.entries<string | boolean>(typed).every(([name, value]) =>
    ["kind", "date", "account", "calculated"].includes(name) || value === "" || value === false);

/** A few words that let the user recognize it. */
export const describeTrade = ({ kind, date, security_text, quantity, amount }: TypedTrade) =>
  [date, actionName(kind), [quantity, security_text].filter(Boolean).join(" "), amount].filter(Boolean).join(", ");

/** The accounts that can hold securities, by the types that say so. */
export const holdsSecurities = (account: Account, types: readonly { id: number; behavior: string }[]) =>
  types.find(({ id }) => id === account.account_type_id)?.behavior === "investment";
