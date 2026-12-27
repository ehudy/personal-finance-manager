import type { ColumnName } from "../../api/client";

export type ColumnId = ColumnName | "account" | "deleted_at";

export interface Column {
  id: ColumnId;
  name: string;
  /** In a text of the usual size. */
  width: number;
  /** Takes a part of the free space. */
  grows?: true;
  isNumber?: true;
  isSortable?: true;
  /** Not shown until the user wants to see it. */
  isExtra?: true;
}

export interface Sorting {
  column: ColumnId;
  descending: boolean;
}

/** How the user has arranged the columns. Without widths, they share the space that there is. */
export interface Layout {
  order: readonly ColumnId[];
  hidden: readonly ColumnId[];
  widths: Readonly<Partial<Record<ColumnId, number>>>;
}

const COLUMNS: Readonly<Record<ColumnId, Column>> = {
  date: { id: "date", name: "Date", width: 90, isSortable: true },
  reference: { id: "reference", name: "Ref", width: 62, isSortable: true },
  payee: { id: "payee", name: "Payee", width: 160, grows: true, isSortable: true },
  category: { id: "category", name: "Category", width: 160, grows: true, isSortable: true },
  transfer_account: { id: "transfer_account", name: "Transfer account", width: 130, grows: true, isSortable: true },
  comment: { id: "comment", name: "Comment", width: 130, grows: true, isSortable: true },
  outgoing: { id: "outgoing", name: "Withdrawal", width: 98, isNumber: true, isSortable: true },
  incoming: { id: "incoming", name: "Deposit", width: 98, isNumber: true, isSortable: true },
  currency: { id: "currency", name: "Currency", width: 74 },
  exchange_rate: { id: "exchange_rate", name: "Exchange rate", width: 108, isNumber: true },
  clear_status: { id: "clear_status", name: "Clr", width: 44, isSortable: true },
  balance: { id: "balance", name: "Balance", width: 108, isNumber: true },
  action: { id: "action", name: "Action", width: 96 },
  quantity: { id: "quantity", name: "Shares", width: 78, isNumber: true },
  price: { id: "price", name: "Price", width: 78, isNumber: true },
  commission: { id: "commission", name: "Commission", width: 98, isNumber: true },
  account: { id: "account", name: "Account", width: 140, grows: true, isSortable: true },
  deleted_at: { id: "deleted_at", name: "Deleted", width: 130, isSortable: true },
};

/** The columns in which something can be typed. */
export const isEditable = (id: ColumnId) =>
  !["currency", "exchange_rate", "clear_status", "balance", "deleted_at"].includes(id);

/** Those that only an investment transaction has. */
const OF_TRADES: readonly ColumnId[] = ["action", "quantity", "price", "commission"];
/** The columns in which an existing payment can be changed. */
export const isChangeable = (id: ColumnId) => isEditable(id) && !OF_TRADES.includes(id);

/** The columns of a list of entries from all accounts. */
export const columnsOf = (...ids: ColumnId[]) => ids.map((id) => COLUMNS[id]);

const EXTRA: readonly ColumnId[] = ["transfer_account", "currency", "exchange_rate"];

/**
 * The columns of a register. A debt grows with a charge, and a payment reduces it. An account that is valued by hand
 * is never reconciled.
 */
export function registerColumns(isDebt: boolean, isForeign = false, isValued = false): Column[] {
  return columnsOf(
    "date", "reference", "payee", "category", "transfer_account", "comment", "outgoing", "incoming", "currency",
    "exchange_rate", "clear_status", "balance", // the state is behind the fields, so that no key has to pass it
  ).map((column) => ({
    ...column,
    ...(isDebt && column.id === "outgoing" && { name: "Charge" }),
    ...(isDebt && column.id === "incoming" && { name: "Payment" }),
    ...(EXTRA.includes(column.id) && !(isForeign && column.id === "exchange_rate") && { isExtra: true }),
    ...(isValued && column.id === "clear_status" && { isExtra: true }),
  }));
}

/** The columns of an investment account. Payments have a payee, and transactions with securities have a security. */
export function investmentColumns(): Column[] {
  return columnsOf(
    "date", "action", "payee", "quantity", "price", "commission", "category", "comment", "outgoing", "incoming", "balance",
    "reference", "transfer_account", "currency", "exchange_rate", "clear_status",
  ).map((column) => ({
    ...column,
    ...(column.id === "payee" && { name: "Security / payee" }),
    ...(column.id === "balance" && { name: "Cash balance" }),
    ...(column.id === "action" && { width: 82 }),
    ...((column.id === "quantity" || column.id === "price") && { width: 68 }),
    ...((column.id === "reference" || column.id === "comment" || column.id === "clear_status" || EXTRA.includes(column.id)) && { isExtra: true }),
  }));
}

export const standardLayout = (columns: readonly Column[]): Layout => ({
  order: columns.map(({ id }) => id),
  hidden: columns.filter(({ isExtra }) => isExtra).map(({ id }) => id),
  widths: {},
});

/** What is shown, in its order. A column of a later version that the layout does not know yet comes last. */
export function visibleColumns(columns: readonly Column[], { order, hidden }: Layout): Column[] {
  const place = (id: ColumnId) => (order.includes(id) ? order.indexOf(id) : order.length);
  return columns.filter(({ id }) => !hidden.includes(id)).sort((one, other) => place(one.id) - place(other.id));
}

const NARROWEST = 0.62;

/**
 * The width of every column. Those with names and other texts share the space that is left. If there is not enough,
 * they become a little narrower, before a part of the table has to be outside of the window.
 */
export function widthsFor(columns: readonly Column[], space: number, scale: number): Record<string, number> {
  const usual = columns.reduce((sum, { width }) => sum + Math.round(width * scale), 0);
  const share = Math.floor((space - usual) / Math.max(1, columns.filter(({ grows }) => grows).length));
  return Object.fromEntries(
    columns.map(({ id, width, grows }) => {
      const own = Math.round(width * scale);
      return [id, grows ? Math.max(Math.round(own * NARROWEST), own + share) : own];
    }),
  );
}

/** The columns with one of them at the place of another. */
export function moved(order: readonly ColumnId[], id: ColumnId, to: ColumnId): ColumnId[] {
  const next = order.filter((one) => one !== id);
  next.splice(order.indexOf(to), 0, id);
  return next;
}
