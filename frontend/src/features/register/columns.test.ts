import { expect, test } from "vitest";
import {
  type Column, columnsOf, type Layout, moved, registerColumns, standardLayout, visibleColumns, widthsFor,
} from "./columns";

const ids = (columns: readonly Column[]) => columns.map(({ id }) => id);
const names = (isDebt: boolean) => registerColumns(isDebt).map(({ name }) => name);

test("a register has every column", () => {
  expect(names(false)).toEqual([
    "Date", "Ref", "Payee", "Category", "Transfer account", "Comment", "Withdrawal", "Deposit", "Currency", "Exchange rate",
    "Clr", "Balance",
  ]);
  expect(names(true)).toEqual(names(false).map((name) => ({ Withdrawal: "Charge", Deposit: "Payment" })[name] ?? name));
});

test("at first, only the columns that are always needed are shown", () => {
  const all = registerColumns(false);
  expect(ids(visibleColumns(all, standardLayout(all)))).toEqual([
    "date", "reference", "payee", "category", "comment", "outgoing", "incoming", "clear_status", "balance",
  ]);
});

test("the user decides about order and visibility, and a column of a later version comes last", () => {
  const all = columnsOf("date", "payee", "outgoing", "incoming", "balance");
  const layout: Layout = { order: ["payee", "date", "outgoing"], hidden: ["outgoing"], widths: {} };
  expect(ids(visibleColumns(all, layout))).toEqual(["payee", "date", "incoming", "balance"]);
});

test("moving a column puts it where the other one was, in both directions", () => {
  expect(moved(["date", "payee", "comment", "balance"], "date", "comment")).toEqual(["payee", "comment", "date", "balance"]);
  expect(moved(["date", "payee", "comment", "balance"], "balance", "payee")).toEqual(["date", "balance", "payee", "comment"]);
});

test("columns with names share the free space, and give way a little if there is too little", () => {
  const columns = columnsOf("date", "payee", "comment", "balance"); // 90, 160, 130 and 108
  expect(widthsFor(columns, 688, 1)).toEqual({ date: 90, payee: 260, comment: 230, balance: 108 });
  expect(widthsFor(columns, 448, 1)).toEqual({ date: 90, payee: 140, comment: 110, balance: 108 });
  expect(widthsFor(columns, 0, 1)).toEqual({ date: 90, payee: 99, comment: 81, balance: 108 });
  expect(widthsFor(columns, 0, 2)).toEqual({ date: 180, payee: 198, comment: 161, balance: 216 });
});
