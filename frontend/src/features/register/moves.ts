import type { KeyboardEvent } from "react";
import { hasCommand } from "../../lib/keys";
import type { ColumnId } from "./columns";

/** A cell of the table. The row is counted from 0, or null for the row of the new entry at the bottom. */
export interface Cell {
  index: number | null;
  column: ColumnId;
}

export interface Extent {
  count: number;
  columns: readonly ColumnId[];
  /** How many rows fit on the screen. */
  page: number;
  hasEntry: boolean;
}

type Key = Pick<KeyboardEvent, "key" | "code" | "ctrlKey" | "metaKey" | "altKey" | "shiftKey">;

/**
 * Where a key leads in the table, or null if it has another meaning. While a text is edited, the keys that move the
 * cursor in the text belong to it.
 */
export function destination(from: Cell, event: Key, { count, columns, page, hasEntry }: Extent, isText: boolean): Cell | null {
  if (event.altKey || event.shiftKey) return null;
  const last = count - 1;
  const row = (index: number): Cell | null => {
    if (index > last && hasEntry) return { ...from, index: null };
    return count === 0 ? null : { ...from, index: Math.min(last, Math.max(0, index)) };
  };
  if (hasCommand(event)) {
    if (event.key === "Home") return row(0);
    return event.key === "End" && count > 0 ? row(last) : null;
  }
  const index = from.index ?? count;
  switch (event.key) {
    case "ArrowUp":
      return row(index - 1);
    case "ArrowDown":
      return from.index === null ? null : row(index + 1);
    case "PageUp":
      return row(index - page);
    case "PageDown":
      return from.index === null ? null : row(Math.min(index === last ? count : last, index + page));
  }
  if (isText) return null;
  const at = columns.indexOf(from.column);
  const column = (place: number): Cell => ({ ...from, column: columns[place] ?? from.column });
  switch (event.key) {
    case "ArrowLeft":
      return column(at - 1);
    case "ArrowRight":
      return column(at + 1);
    case "Home":
      return column(0);
    case "End":
      return column(columns.length - 1);
    default:
      return null;
  }
}
