import { type FocusEvent, useLayoutEffect, useRef, useState } from "react";
import type { EntryOnStatement, ImportRow, ImportSummary } from "../../api/client";
import { Button } from "../../components/Button";
import { formatDay } from "../../lib/dates";

export const STATES: Readonly<Record<ImportRow["state"], string>> = {
  new: "New", matched: "Matched", created: "Added", duplicate: "Already imported", ignored: "Ignored", error: "Not readable",
};

export const number = (count: number, one: string, several: string) =>
  `${count.toLocaleString("en")} ${count === 1 ? one : several}`;

/** What became of the rows of a file, for example "12 matched, 3 added, 1 still open". */
export function summaryOf({ matched, created, duplicate, ignored, error, new: open }: ImportSummary["counts"]): string {
  const parts: [number, string][] = [
    [open, "still open"], [matched, "matched"], [created, "added"], [duplicate, "already imported"], [ignored, "ignored"],
    [error, "not readable"],
  ];
  return parts.filter(([count]) => count > 0).map(([count, name]) => `${count.toLocaleString("en")} ${name}`).join(", ");
}

/** An entry of the register in a few words. */
export function EntryText({ entry }: { entry: EntryOnStatement }) {
  return (
    <>
      <span className="tabular-nums">{formatDay(entry.date)}</span>
      {entry.description && (
        <>
          , <bdi>{entry.description}</bdi>
        </>
      )}
      {entry.reference && (
        <>
          , ref. <bdi>{entry.reference}</bdi>
        </>
      )}
    </>
  );
}

/** Shows a long list in parts, because nobody looks at thousands of rows at once, and the browser would be slow. */
export function useParts<Item>(all: readonly Item[], size = 200) {
  const [limit, setLimit] = useState(size);
  const rest = all.length - limit;
  return {
    shown: all.slice(0, limit),
    more: rest > 0 && (
      <Button size="small" className="mt-2" onClick={() => { setLimit(limit + size); }}>
        Show {Math.min(rest, size).toLocaleString("en")} more of {rest.toLocaleString("en")}
      </Button>
    ),
  };
}

/** What the user presses for one row. When the row is done and disappears, the keyboard goes to the next one. */
export const DECISION = { "data-decision": "" };

export function useNextDecision() {
  const area = useRef<HTMLDivElement>(null);
  const place = useRef<number | null>(null);
  const all = () => [...(area.current?.querySelectorAll<HTMLElement>("[data-decision]") ?? [])];
  useLayoutEffect(() => {
    if (place.current === null || document.activeElement !== document.body) return;
    const rest = all();
    rest[Math.min(place.current, rest.length - 1)]?.focus();
  });
  return {
    ref: area,
    onFocus: (event: FocusEvent) => {
      const index = all().indexOf(event.target as HTMLElement);
      place.current = index === -1 ? null : index;
    },
    onBlur: () => {
      place.current = null; // not reported for an element that disappears
    },
  };
}
