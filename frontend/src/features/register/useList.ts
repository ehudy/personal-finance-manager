import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router";
import { useShortcuts } from "../../components/useShortcuts";
import { isCommand } from "../../lib/keys";
import { useArrangement } from "./arrangement";
import { type Column, isEditable, type Layout } from "./columns";
import { endWidth, type GridHandle, textScale } from "./Grid";
import { useWidth } from "./layout";
import type { Cell } from "./moves";
import { NOT_YET, type Source, useRows } from "./rows";
import { useFilter } from "./useFilter";
import { sortedBy, withConditions } from "./view";

/** Where the keyboard is. The row is found again by its number if others are added or sorted. */
interface Active extends Cell {
  id: number | null;
  transactionId: number | null;
}

interface ListOptions {
  source: Source;
  /** Every column that there is. */
  all: readonly Column[];
  /** How the user has arranged them, or null for the usual way. */
  layout: Layout | null;
  onLayout: (layout: Layout | null) => void;
  /** There is a row for a new entry at the bottom. */
  hasEntry?: boolean;
  /** The keyboard begins there. */
  beginsAtEntry?: boolean;
  /** A transaction where the keyboard begins instead. */
  wanted?: number | null;
  /** Asked before other rows are shown. It goes on when nothing can be lost by that. */
  before?: (next: () => void) => void;
}

const atOnce = (next: () => void) => {
  next();
};

/** A list of entries: its columns, its rows, what is searched, and where the keyboard is. */
export function useList({
  source, all, layout, onLayout, hasEntry = false, beginsAtEntry = false, wanted = null, before = atOnce,
}: ListOptions) {
  const [measure, space] = useWidth();
  const [scale] = useState(textScale);
  const arrangement = useArrangement(all, layout, onLayout, space - endWidth(hasEntry), scale);
  const { columns } = arrangement;
  const { rows, problem, cover, setView, reveal } = useRows(source, wanted);
  const grid = useRef<GridHandle>(null);
  const searchBox = useRef<HTMLInputElement>(null);

  const first = columns.find(({ id }) => !hasEntry || isEditable(id))?.id ?? "date";
  const [active, setActive] = useState<Active>({
    index: beginsAtEntry && wanted === null ? null : 0, id: null, transactionId: wanted, column: first,
  });
  const index = active.index === null || rows === null || rows.count === 0 ? null : (
    rows.indexOf((row) => row.id === active.id) ??
    rows.indexOf((row) => row.transaction_id === active.transactionId) ??
    Math.min(active.index, rows.count - 1)
  );
  const isShown = columns.some(({ id }) => id === active.column);
  const column = isShown && (index !== null || isEditable(active.column)) ? active.column : first;

  // The user chooses the page in the sidebar on which they already are.
  const { key } = useLocation();
  useEffect(() => {
    grid.current?.focus();
  }, [key]);

  function goTo(to: Cell) {
    const row = to.index === null ? undefined : rows?.at(to.index);
    setActive({ ...to, id: row?.id ?? null, transactionId: row?.transaction_id ?? null });
    grid.current?.focus();
  }

  const filter = useFilter(before, (conditions, wanted = active.transactionId ?? undefined) => {
    setView((view) => withConditions(view, conditions), wanted ?? null);
  });

  useShortcuts([
    {
      fits: (event) => isCommand(event, "F"),
      run: () => {
        searchBox.current?.focus();
        searchBox.current?.select();
      },
    },
  ]);

  return {
    source, all, arrangement, columns, scale, measure, grid, searchBox, rows, problem, cover, reveal, filter,
    /** What the table shows. A new entry can be typed before the others are loaded. */
    shown: rows ?? (beginsAtEntry && wanted === null && problem === null ? NOT_YET : null),
    /** The active cell. The index is null in the row of the new entry, or if there are no rows. */
    index,
    column,
    row: index === null ? undefined : rows?.at(index),
    /** Where a new entry begins. */
    first,
    goTo,
    /** The keyboard goes to the cell where it was. */
    focus: () => {
      grid.current?.focus();
    },
    /** The keyboard goes to the first row that was found, or to the last one if the latest entries are there. */
    goToFound: () => {
      const isNothing = hasEntry && rows?.count === 0; // later, the keyboard must not jump into an older entry
      goTo({ index: isNothing ? null : rows?.startsAtEnd ? Number.MAX_SAFE_INTEGER : 0, column });
    },
    sort: ({ id, isSortable }: Column) => {
      if (!isSortable) return;
      before(() => {
        setView((view) => sortedBy(view, id, source.usual), active.transactionId);
      });
    },
  };
}

export type List = ReturnType<typeof useList>;
