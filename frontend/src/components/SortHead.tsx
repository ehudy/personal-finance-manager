import { ArrowDown, ArrowUp } from "lucide-react";
import { type ReactNode, useState } from "react";
import { cn } from "../lib/cn";
import { byName } from "../lib/sort";
import { HEAD } from "./table";

/** The column by which a small table is sorted, or null for its usual order. */
export type Order<Column extends string> = { column: Column; descending: boolean } | null;

/**
 * The order of a small table. A click on a heading sorts, a second one turns around, a third one ends it. Of amounts, the
 * largest are wanted first.
 */
export function useOrder<Column extends string>() {
  const [order, setOrder] = useState<Order<Column>>(null);
  const sortBy = (column: Column, largestFirst = false) => {
    setOrder((old) => (
      old?.column !== column ? { column, descending: largestFirst }
        : old.descending === largestFirst ? { column, descending: !largestFirst } : null
    ));
  };
  return { order, sortBy };
}

/** Rows with the same text stay in their usual order. Empty texts come last. */
export function sortedByText<Row, Column extends string>(
  rows: readonly Row[], order: Order<Column>, textOf: (row: Row, column: Column) => string,
): Row[] {
  if (order === null) return [...rows];
  return [...rows].sort((one, other) => {
    const [first, second] = [textOf(one, order.column), textOf(other, order.column)];
    if (first === "" || second === "") return first === second ? 0 : first === "" ? 1 : -1;
    return byName({ name: first }, { name: second }) * (order.descending ? -1 : 1);
  });
}

export function SortHead<Column extends string>({ column, order, onSort, className, children }: {
  column: Column; order: Order<Column>; onSort: (column: Column) => void; className?: string; children: ReactNode;
}) {
  const isSorted = order?.column === column;
  const Arrow = order?.descending ? ArrowDown : ArrowUp;
  return (
    <th
      className={cn(HEAD, "p-0", className)}
      {...(isSorted && { "aria-sort": order.descending ? "descending" : "ascending" })}
    >
      <button
        type="button"
        className="flex w-full items-center gap-1 px-2 py-1.5 text-left hover:bg-slate-200"
        onClick={() => {
          onSort(column);
        }}
      >
        {children}
        {isSorted && <Arrow aria-hidden="true" className="size-3 shrink-0" />}
      </button>
    </th>
  );
}
