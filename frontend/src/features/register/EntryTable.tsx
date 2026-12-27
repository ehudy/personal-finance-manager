import { ListPlus } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";
import { Button } from "../../components/Button";
import { ProblemBox } from "../../components/ProblemBox";
import { today } from "../../lib/dates";
import { commandName } from "../../lib/keys";
import { formatMoney } from "../../lib/money";
import { ColumnMenu } from "./ColumnMenu";
import type { Column } from "./columns";
import { EXPLANATION, explanationFor } from "./EntryCell";
import { Grid } from "./Grid";
import { Toolbar } from "./Toolbar";
import type { EntryState } from "./useEntry";
import type { List } from "./useList";
import { isFiltered, sortingOf } from "./view";

type Own = "ref" | "measure" | "arrangement" | "scale" | "sorting" | "onSort" | "corner" | "rows" | "onSight" | "active" | "isUpcoming";

interface EntryTableProps extends Omit<ComponentProps<typeof Grid>, Own> {
  list: List;
  /** What stands above the table, beside the search. */
  children?: ReactNode;
}

/** The table of a list, with the search and the filter above it. It fills the page. */
export function EntryTable({ list, children, nothing, ...props }: EntryTableProps) {
  const {
    source, all, arrangement, scale, measure, grid, searchBox, shown: rows, problem, cover, filter, index, column, sort, focus,
    goToFound,
  } = list;
  const nameOf = (id: string) => all.find((one) => one.id === id)?.name ?? "";
  const now = today();
  return (
    <>
      <Toolbar
        filter={filter}
        searchBox={searchBox}
        directions={{ outgoing: nameOf("outgoing"), incoming: nameOf("incoming") }}
        onFound={goToFound}
        onLeave={focus}
      >
        {children}
      </Toolbar>
      {rows === null ? (
        <div className="flex-1">{problem && <ProblemBox problem={problem} />}</div>
      ) : (
        <Grid
          ref={grid}
          measure={measure}
          arrangement={arrangement}
          scale={scale}
          sorting={sortingOf(rows.wantedView, source.usual)}
          onSort={sort}
          corner={<ColumnMenu all={all} arrangement={arrangement} onClose={focus} />}
          rows={rows}
          onSight={cover}
          active={{ index, column }}
          nothing={isFiltered(rows.view) ? "Nothing was found." : nothing}
          isUpcoming={(row) => row.deleted_at === null && row.date > now}
          {...props}
        />
      )}
    </>
  );
}

/** Below a list with a row for new entries: the way to all details, and what is wrong with the typed row. */
export function TypingBar({ state, columns, explanation, onDetails, children }: {
  state: EntryState; columns: readonly Column[]; onDetails: () => void; children: ReactNode;
  /** What is wrong, if the row is something else than an entry. */
  explanation?: string | null;
}) {
  return (
    <div className="mt-2 flex min-h-7 shrink-0 items-center gap-3 text-sm">
      <Button size="small" title={`All fields, and several categories (${commandName("S")})`} onClick={onDetails}>
        <ListPlus aria-hidden="true" />
        Split / details ...
      </Button>
      <p id={EXPLANATION} role="alert" className="min-w-0 text-red-700">
        {explanation === undefined ? explanationFor(state, columns) : explanation}
      </p>
      {children}
    </div>
  );
}

/** The user would look in vain for an entry that was just saved, because the search or the filter hides it. */
export function HiddenNote({ list: { rows, filter, focus }, saved }: { list: List; saved: number | null }) {
  if (!rows?.isHidden || saved === null || rows.jump.to !== saved) return null;
  return (
    <p className="text-slate-600">
      The saved entry does not fit the search or the filter.{" "}
      <Button
        size="small"
        onClick={() => {
          filter.clear(saved);
          focus();
        }}
      >
        Show everything
      </Button>
    </p>
  );
}

/** How many entries there are, and what they add up to if only a part of them is shown. */
export function Count({ list: { rows }, currency }: { list: List; currency?: string }) {
  if (rows === null) return null;
  const { count, sum, view } = rows;
  const number = `${count.toLocaleString("en")} ${count === 1 ? "entry" : "entries"}`;
  return (
    <p className="ml-auto shrink-0 text-slate-500 tabular-nums">
      {isFiltered(view) ? `${number} found` : number}
      {isFiltered(view) && sum !== null && `, ${formatMoney(sum, currency)}`}
    </p>
  );
}
