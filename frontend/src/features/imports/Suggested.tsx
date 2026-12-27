import { ArrowLeftRight, CircleHelp, Plus, Search } from "lucide-react";
import type { EntryOnStatement, ImportRow } from "../../api/client";
import { Button } from "../../components/Button";
import { Menu } from "../../components/Menu";
import { Money } from "../../components/Money";
import { BODY_ROW, CELL, CELL_MENU, HEAD, HEAD_AMOUNT, HEAD_MENU, NUMBER, TABLE } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay } from "../../lib/dates";
import { DECISION, EntryText, useParts } from "./parts";

export type Suggested = ImportRow & { suggestion: EntryOnStatement };

interface SuggestedRowsProps {
  rows: readonly Suggested[];
  isBusy: boolean;
  onMatch: (rows: readonly Suggested[]) => void;
  /** The user looks for the entry themself. */
  onSearch: (row: ImportRow) => void;
  /** The suggestion is wrong, and the entry is not in the register yet. */
  onReject: (row: ImportRow) => void;
}

/** Rows for which an entry with the same amount was found. The user decides about each of them, or about all certain ones. */
export function SuggestedRows({ rows, isBusy, onMatch, onSearch, onReject }: SuggestedRowsProps) {
  const { shown, more } = useParts(rows);
  return (
    <>
      <table className={TABLE} aria-label="Suggested matches">
        <thead>
          <tr>
            <th className={cn(HEAD, "w-26")}>Date</th>
            <th className={HEAD}>In the file</th>
            <th className={cn(HEAD_AMOUNT, "w-30")}>Amount</th>
            <th className={HEAD}>In the register</th>
            <th className={cn(HEAD, "w-36")}>Suggestion</th>
            <th className={cn(HEAD, "w-24")}><span className="sr-only">Decision</span></th>
            <th className={HEAD_MENU}><span className="sr-only">Actions</span></th>
          </tr>
        </thead>
        <tbody>
          {shown.map((row) => (
            <tr key={row.id} className={BODY_ROW}>
              <td className={cn(CELL, "tabular-nums")}>{row.date && formatDay(row.date)}</td>
              <td className={CELL}>
                <bdi>{row.description}</bdi>
                {row.reference && <span className="text-slate-500"> ref. <bdi>{row.reference}</bdi></span>}
              </td>
              <td className={cn(CELL, NUMBER)}>{row.amount && <Money amount={row.amount} />}</td>
              <td className={CELL}><EntryText entry={row.suggestion} /></td>
              <td className={CELL}>
                {row.is_certain ? (
                  <span className="inline-flex items-center gap-1 text-emerald-800">
                    <ArrowLeftRight aria-hidden="true" className="size-4 shrink-0" />
                    Only one fits
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 text-amber-800">
                    <CircleHelp aria-hidden="true" className="size-4 shrink-0" />
                    Please check
                  </span>
                )}
              </td>
              <td className="px-2 py-0.5 text-right">
                <Button {...DECISION} size="small" isBusy={isBusy} aria-label={`Match row ${row.number}`} onClick={() => { onMatch([row]); }}>
                  Match
                </Button>
              </td>
              <td className={CELL_MENU}>
                <Menu
                  label={`Other possibilities for row ${row.number}`}
                  items={[
                    { label: "It is another entry ...", icon: Search, onSelect: () => { onSearch(row); } },
                    { label: "It is not in the register yet", icon: Plus, onSelect: () => { onReject(row); } },
                  ]}
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {more}
    </>
  );
}
