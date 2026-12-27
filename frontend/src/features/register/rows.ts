import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { Page, Row, Rows, View } from "../../api/client";
import type { Sorting } from "./columns";
import { sortingOf } from "./view";

/** Where rows come from: a register, all entries, or the recycle bin. */
export interface Source {
  key: readonly (string | number)[];
  load: (view: View, page: Page, signal: AbortSignal) => Promise<Rows>;
  /** The order that the server uses if nothing else is wanted. */
  usual: Sorting;
  /** The user begins at the first row, although the latest entries are at the end. */
  beginsAtTop?: true;
}

/** So many rows are loaded at once. New ones are loaded before the last of them come into sight. */
const SIZE = 300;
const MARGIN = 60;

/** If the latest entries are at the end, the user begins there. */
function startsAtEnd(view: View, { usual, beginsAtTop }: Source): boolean {
  const { column, descending } = sortingOf(view, usual);
  return !beginsAtTop && column === "date" && !descending;
}

/** Another place that the user wants to see: an entry, or the beginning of a new view if it is not there. */
interface Jump {
  to: number | null;
  isNewView: boolean;
}

interface Position {
  view: View;
  /** What is loaded: the rows around this transaction, or, if there is none, from the offset on. */
  around: number | null;
  offset: number | null;
  jump: Jump;
  /** Whether that entry was not there. Other rows can be loaded since then. */
  wasHidden: boolean;
}

const begin = (source: Source, view: View, around: number | null): Position => ({
  view, around, offset: startsAtEnd(view, source) ? null : 0, jump: { to: around, isNewView: true }, wasHidden: false,
});

export interface LoadedRows {
  /** What these rows are. */
  view: View;
  /** What the user wants to see. While it is loaded, the previous rows stay. */
  wantedView: View;
  /** Whether these are the wanted rows. */
  isCurrent: boolean;
  count: number;
  sum: string | null;
  /** What exactly is in the recycle bin, if these are its rows. */
  recycleBin: string | null;
  at: (index: number) => Row | undefined;
  /** The place of the first one that fits, if it is among those that are loaded. */
  indexOf: (fits: (row: Row) => boolean) => number | null;
  /** Another object each time the user wants to see another place. */
  jump: Jump;
  /** The row there, if it is among those that are loaded. */
  target: number | null;
  /** The entry was saved, but it does not belong to this view. */
  isHidden: boolean;
  /** Whether the first row that matters is the last one. */
  startsAtEnd: boolean;
}

/** Before anything is loaded for the first time. */
export const NOT_YET: LoadedRows = {
  view: {}, wantedView: {}, isCurrent: false, count: 0, sum: null, recycleBin: null, at: () => undefined, indexOf: () => null,
  jump: { to: null, isNewView: true }, target: null, isHidden: false, startsAtEnd: true,
};

/**
 * The rows of a list, of which only a part is loaded. All of them come with one answer, so they always fit together,
 * even if something is changed at the same time. `wanted` is a transaction that should be in sight.
 */
export function useRows(source: Source, wanted: number | null = null) {
  const client = useQueryClient();
  const [position, setPosition] = useState(() => begin(source, {}, wanted));
  const { view, around, offset, jump, wasHidden } = position;
  const keyOf = (one: Position) => ["rows", ...source.key, one.view, one.around, one.offset];
  const { data, error, isFetching, isPlaceholderData } = useQuery({
    queryKey: keyOf(position),
    queryFn: async ({ signal }) => ({ ...(await source.load(view, { around, offset, limit: SIZE }, signal)), view }),
    placeholderData: keepPreviousData,
    gcTime: 0, // Rows that are not on the screen are forgotten. Otherwise an old balance could appear for a moment.
  });
  const first = data?.offset ?? 0;
  const count = data?.count ?? 0;

  function indexOf(fits: (row: Row) => boolean): number | null {
    const index = data?.rows.findIndex(fits) ?? -1;
    return index === -1 ? null : first + index;
  }

  const isFromEnd = startsAtEnd(view, source);
  const start = count === 0 || !jump.isNewView ? null : isFromEnd ? count - 1 : 0;
  const found = jump.to === null ? null : indexOf(({ transaction_id }) => transaction_id === jump.to);
  const isHidden = wasHidden || (!jump.isNewView && around === jump.to && !isPlaceholderData && found === null);
  const rows: LoadedRows | null = data ? {
    view: data.view,
    wantedView: view,
    isCurrent: !isPlaceholderData,
    count,
    sum: data.sum,
    recycleBin: data.recycle_bin,
    at: (index) => data.rows[index - first],
    indexOf,
    jump,
    target: found ?? start,
    isHidden,
    startsAtEnd: isFromEnd,
  } : null;

  return {
    /** Null until something is loaded for the first time. */
    rows,
    problem: error,

    /** Loads the part that the user sees. Only one part at a time, so nothing piles up while scrolling. */
    cover: (from: number, to: number) => {
      if (data === undefined || isFetching) return;
      const end = first + data.rows.length;
      const isMissing = (from < first + MARGIN && first > 0) || (to >= end - MARGIN && end < count);
      if (!isMissing) return;
      const middle = Math.max(0, Math.floor((from + to - SIZE) / 2));
      const next = middle + SIZE >= count && isFromEnd ? null : middle;
      if (around === null && next === offset) return; // it was already asked for
      setPosition({ ...position, around: null, offset: next, wasHidden: isHidden });
    },

    /** Shows something else. If the transaction is still there, it stays in sight. */
    setView: (update: (old: View) => View, keep: number | null) => {
      setPosition((old) => {
        const next = update(old.view);
        return JSON.stringify(next) === JSON.stringify(old.view) ? old : begin(source, next, keep);
      });
    },

    /** Brings an entry into sight, for example because it was just saved. */
    reveal: (transactionId: number) => {
      setPosition((old) => {
        const loaded = client.getQueryData<Rows>(keyOf(old))?.rows ?? [];
        const isLoaded = loaded.some(({ transaction_id }) => transaction_id === transactionId);
        const jump = { to: transactionId, isNewView: false };
        return { ...old, ...(!isLoaded && { around: transactionId }), jump, wasHidden: false };
      });
    },
  };
}
