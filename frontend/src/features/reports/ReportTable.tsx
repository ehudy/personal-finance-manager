import { ArrowDown, ArrowUp, ChevronDown, ChevronRight } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import type { ReportCell, ReportColumn, ReportRow as Row, ReportTable as Table } from "../../api/client";
import { Button } from "../../components/Button";
import { Estimate } from "../../components/Estimate";
import { Money } from "../../components/Money";
import { type Order, useOrder } from "../../components/SortHead";
import { BODY_ROW, CELL } from "../../components/table";
import { cn } from "../../lib/cn";
import { formatDay } from "../../lib/dates";
import { compareNumbers, formatNumber, isZero } from "../../lib/money";
import { byName } from "../../lib/sort";
import { Sum } from "./LinesDialog";

/** "September 2026" becomes "Sep 2026", so that a whole year fits beside each other. */
const heading = ({ title }: ReportColumn) => title.replace(/^([A-Z][a-z]{2})[a-z]* (\d{4})$/, "$1 $2");

/** In units of the font: as wide as the longest number, or as the longest word above it. Names have a fixed width. */
function widthOf(column: ReportColumn, index: number, { rows, is_list }: Table): number {
  if (column.kind === "text") return index === 0 ? 19 : 9.5;
  const title = heading(column);
  const words = title.length <= 12 ? [title] : title.split(" ");
  const mark = rows.some(({ cells }) => cells[index]?.is_estimate) ? 2.5 : 0;
  const numbers = rows.map(({ cells }) => {
    const text = cells[index]?.text ?? "unknown";
    // With the sign of the currency, and commas between the thousands.
    return column.kind === "money" ? text.length + 1 + Math.floor(Math.max(0, text.replace("-", "").length - 4) / 3) : text.length + 1;
  });
  // An arrow beside the heading shows how the rows are sorted.
  return Math.max(...words.map(({ length }) => length + (is_list ? 2 : 0)), ...numbers) * 0.6 + 1.5 + mark;
}
const isText = ({ kind }: ReportColumn) => kind === "text" || kind === "date";

export const percentText = (text: string) => (text === "" ? "" : `${formatNumber(text)}%`);

interface ContentProps {
  cell: ReportCell;
  column: ReportColumn;
  currency: string | null;
  title: string;
}

function Content(props: ContentProps) {
  return (
    <>
      {props.cell.is_estimate && <Estimate />}
      <Text {...props} />
    </>
  );
}

function Text({ cell: { text, lines, link }, column, currency, title }: ContentProps) {
  if (text === null) return <span className="text-amber-800">unknown</span>;
  if (text === "") return null;
  switch (column.kind) {
    case "money": {
      const own = column.currency ?? currency;
      if (isZero(text)) return <Money amount={text} className="text-slate-500" />;
      if (lines && own !== null) return <Sum amount={text} currency={own} title={title} wanted={lines} className="underline decoration-slate-300 decoration-dotted underline-offset-3" />;
      return <Money amount={text} {...(own !== null && { currency: own })} />;
    }
    case "percent":
      return percentText(text);
    case "number":
      return formatNumber(text);
    case "date":
      return /^\d{4}-/.test(text) ? formatDay(text) : text;
    default:
      return link == null ? <bdi>{text}</bdi> : <Link to={link} className="text-accent hover:underline"><bdi>{text}</bdi></Link>;
  }
}

/** A main row with the rows below it. A sum stands alone, at the end. */
interface Group {
  main: Row;
  parts: Row[];
}

function groupsOf(rows: readonly Row[]): Group[] {
  const groups: Group[] = [];
  for (const row of rows) {
    const last = groups.at(-1);
    if (row.level > 0 && last) last.parts.push(row);
    else groups.push({ main: row, parts: [] });
  }
  return groups;
}

/** The parts of a row stay below it. What is unknown or empty comes last, and so do sums. */
function sorted(groups: readonly Group[], order: Order<string>, columns: readonly ReportColumn[]): Group[] {
  if (order === null) return [...groups];
  const place = Number.parseInt(order.column, 10);
  const column = columns[place];
  const compare = (one: Row, other: Row) => {
    if (one.is_sum !== other.is_sum) return one.is_sum ? 1 : -1;
    const [first, second] = [one.cells[place]?.text ?? "", other.cells[place]?.text ?? ""];
    if (first === "" || second === "") return first === second ? 0 : first === "" ? 1 : -1;
    const result = column && isText(column) ? byName({ name: first }, { name: second }) : compareNumbers(first, second);
    return order.descending ? -result : result;
  };
  return groups
    .map(({ main, parts }) => ({ main, parts: [...parts].sort(compare) }))
    .sort((one, other) => compare(one.main, other.main));
}

function Head({ column, index, order, onSort }: { column: ReportColumn; index: number; order: Order<string>; onSort: (() => void) | null }) {
  const own = order?.column === String(index) ? order : null;
  const Arrow = own?.descending ? ArrowDown : ArrowUp;
  const text = heading(column) || <span className="sr-only">Name</span>;
  return (
    <th
      className={cn(
        "border-y border-slate-200 bg-slate-100 align-bottom font-semibold text-slate-600",
        isText(column) ? "text-left" : "text-right", index === 0 && "sticky left-0 z-10", onSort === null && "px-2 py-1.5",
      )}
      {...(own && { "aria-sort": own.descending ? "descending" : "ascending" })}
    >
      {onSort === null ? text : (
        <button
          type="button" title="Sort by this column" onClick={onSort}
          className={cn("flex w-full items-end gap-1 px-2 py-1.5 hover:bg-slate-200", isText(column) ? "text-left" : "justify-end text-right")}
        >
          {own && <Arrow aria-hidden="true" className="mb-0.5 size-3.5 shrink-0" />}
          <span>{text}</span>
        </button>
      )}
    </th>
  );
}

/**
 * Its columns are as wide as they need to be, so that a number is never far away from its name. A list can be sorted,
 * and the parts below its rows can be hidden.
 */
export function ReportTable({ table }: { table: Table }) {
  const { title, columns, is_list } = table;
  const { order, sortBy } = useOrder<string>();
  const [closed, setClosed] = useState<ReadonlySet<string>>(new Set());
  const nameOf = (row: Row) => row.cells[0]?.text ?? "";
  const groups = is_list ? sorted(groupsOf(table.rows), order, columns) : table.rows.map((main) => ({ main, parts: [] }));
  const withParts = groups.filter(({ parts }) => parts.length > 0).map(({ main }) => nameOf(main));
  const rows = groups.flatMap(({ main, parts }) => [main, ...(closed.has(nameOf(main)) ? [] : parts)]);
  const widths = columns.map((column, index) => widthOf(column, index, table));
  return (
    <>
    {withParts.length > 0 && (
      <p className="mb-1.5 flex gap-2">
        <Button size="small" disabled={withParts.every((name) => !closed.has(name))} onClick={() => { setClosed(new Set()); }}>Expand all</Button>
        <Button size="small" disabled={withParts.every((name) => closed.has(name))} onClick={() => { setClosed(new Set(withParts)); }}>Collapse all</Button>
      </p>
    )}
    <div className="max-w-full overflow-x-auto" role="group" aria-label={title} tabIndex={0}>
      <table className="table-fixed border-separate border-spacing-0 border-b border-slate-200 text-sm" aria-label={title} style={{ width: `${widths.reduce((sum, one) => sum + one, 0)}em` }}>
        <colgroup>
          {columns.map((_, index) => (
            <col key={index} style={{ width: `${widths[index] ?? 0}em` }} />
          ))}
        </colgroup>
        <thead>
          <tr>
            {columns.map((column, index) => (
              <Head
                key={index} column={column} index={index} order={order}
                onSort={is_list ? () => { sortBy(String(index), !isText(column)); } : null}
              />
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, place) => {
            const name = nameOf(row);
            const isOpen = !closed.has(name);
            const Chevron = isOpen ? ChevronDown : ChevronRight;
            return (
              <tr key={place} className={cn(BODY_ROW, "group", row.is_sum && "font-semibold")}>
                {columns.map((column, index) => {
                  const cell = row.cells[index];
                  return (
                    <td
                      key={index}
                      className={cn(
                        CELL, "border-b border-slate-100", isText(column) ? "break-words" : "text-right tabular-nums",
                        index === 0 && "sticky left-0 bg-white group-hover:bg-accent-soft",
                        index === 0 && row.level === 1 && (is_list ? "pl-9" : "pl-6"), index === 0 && row.level > 1 && "pl-10",
                        index === 0 && row.level === 0 && withParts.length > 0 && "relative pl-6",
                      )}
                    >
                      {index === 0 && row.level === 0 && !row.is_sum && withParts.includes(name) && (
                        <button
                          type="button" aria-expanded={isOpen} aria-label={`Subcategories of ${name}`}
                          className="absolute top-1/2 left-0.5 -translate-y-1/2 rounded p-0.5 text-slate-500 hover:bg-slate-200"
                          onClick={() => {
                            setClosed((old) => (isOpen ? new Set([...old, name]) : new Set([...old].filter((one) => one !== name))));
                          }}
                        >
                          <Chevron aria-hidden="true" className="size-4" />
                        </button>
                      )}
                      {cell && <Content cell={cell} column={column} currency={row.currency ?? null} title={[name, column.title].filter(Boolean).join(", ")} />}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
    </>
  );
}
