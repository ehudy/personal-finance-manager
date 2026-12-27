import { defaultRangeExtractor, useVirtualizer } from "@tanstack/react-virtual";
import { EllipsisVertical } from "lucide-react";
import {
  type ClipboardEvent, type CSSProperties, type KeyboardEvent, memo, type MouseEvent, type ReactNode, type Ref, useCallback,
  useEffect, useImperativeHandle, useLayoutEffect, useReducer, useRef,
} from "react";
import type { Row } from "../../api/client";
import { type MenuItem, RightClickMenu } from "../../components/Menu";
import { cn } from "../../lib/cn";
import { hasCommand, isTyping, opensMenu } from "../../lib/keys";
import type { Arrangement } from "./arrangement";
import type { Column, ColumnId, Sorting } from "./columns";
import { Head } from "./Head";
import { type Cell, destination } from "./moves";
import type { LoadedRows } from "./rows";

/** The size of the text, compared with the usual one. A browser can be set to larger text. */
export const textScale = () => Number.parseInt(getComputedStyle(document.documentElement).fontSize || "14", 10) / 14;
const ROW = 28;
/** The place at the end of a row: for its menu, or for the two buttons of a row that is typed. */
export const endWidth = (hasEntry: boolean) => (hasEntry ? 56 : 28);

const CELL = "truncate border-r border-slate-100 px-2 outline-none focus:outline-2 focus:-outline-offset-2 focus:outline-accent";
const EDITED = "min-w-0 border-r border-slate-200 outline-none focus:outline-2 focus:-outline-offset-2 focus:outline-accent";

const UPCOMING_LINE = "before:absolute before:inset-x-0 before:-top-px before:border-t before:border-dashed before:border-accent";

export interface GridHandle {
  /** The keyboard goes to the active cell as soon as it is drawn. */
  focus: () => void;
}

interface GridProps {
  ref: Ref<GridHandle>;
  label: string;
  /** Finds out how much space there is for the columns, without the scroll bar that some systems always show. */
  measure: (element: HTMLElement) => () => void;
  arrangement: Arrangement;
  scale: number;
  sorting: Sorting;
  onSort: (column: Column) => void;
  corner: ReactNode;
  rows: LoadedRows;
  /** Which rows are in sight, so that they can be loaded. */
  onSight: (from: number, to: number) => void;
  /** What a cell shows. It stays the same function as long as nothing it shows has changed. */
  content: (row: Row, column: Column) => ReactNode;
  active: Cell;
  /** The user goes to a cell, with the keyboard or with a click. */
  onGo: (to: Cell) => void;
  /** Enter, F2, a second click, or a key that writes something. Without it, Enter shows the menu. */
  onOpen?: (row: Row, column: ColumnId, key?: KeyboardEvent) => void;
  menu: (row: Row) => readonly MenuItem[];
  /** The fields of the active row, while it is edited. */
  editor?: ((column: Column) => ReactNode) | undefined;
  /** The fields of the new entry, below the last row. `key` is another one for every entry. */
  entry?: { key: string; cell: (column: Column) => ReactNode } | undefined;
  /** Behind the fields of the row that is typed. */
  end?: ReactNode;
  /** Whether an entry has a date after today, so it is not part of the balance yet. */
  isUpcoming?: (row: Row) => boolean;
  /** Enter and Esc in one of these fields. */
  onSave?: () => void;
  onCancel?: () => void;
  /** Sees every key before anything else does. */
  onKeyDownCapture?: (event: KeyboardEvent) => void;
  /** An entry that was just saved. */
  saved?: number | null;
  /** Shown if there are no rows. */
  nothing: string;
}

function cellOf(target: EventTarget): Cell | null {
  const place = target instanceof Element ? target.closest<HTMLElement>("[data-cell]")?.dataset.cell : undefined;
  if (place === undefined) return null;
  const [row = "", column = ""] = place.split(":");
  return { index: row === "new" ? null : Number.parseInt(row, 10), column: column as ColumnId };
}

const nameOf = ({ index, column }: Cell) => `${index ?? "new"}:${column}`;

interface PlainRowProps {
  row: Row | undefined;
  index: number;
  columns: readonly Column[];
  content: GridProps["content"];
  /** The column with the keyboard, if this row is the active one. */
  activeColumn: ColumnId | null;
}

/** A row that is not edited. It is drawn again only if something in it has changed. */
const PlainRow = memo(function PlainRow({ row, index, columns, content, activeColumn }: PlainRowProps) {
  return (
    <>
      {columns.map((column, place) => (
        <div
          key={column.id}
          role="gridcell"
          aria-colindex={place + 1}
          data-cell={nameOf({ index, column: column.id })}
          tabIndex={column.id === activeColumn ? 0 : -1}
          className={cn(CELL, column.isNumber && "text-right tabular-nums")}
        >
          {row && content(row, column)}
        </div>
      ))}
      <div role="gridcell" aria-colindex={columns.length + 1}>
        <button
          type="button"
          data-menu={index}
          aria-label="Actions"
          tabIndex={activeColumn === null ? -1 : 0}
          className={cn(
            "flex size-full items-center justify-center text-slate-500 hover:text-slate-900",
            activeColumn === null && "opacity-0 group-hover:opacity-100",
          )}
        >
          <EllipsisVertical aria-hidden="true" className="size-4" />
        </button>
      </div>
    </>
  );
});

/**
 * A table of entries for the keyboard and the mouse. It draws only the rows in sight, and knows nothing about what
 * an entry is: what is typed, saved or loaded is decided outside of it.
 */
export function Grid({
  ref, label, measure, arrangement, scale, sorting, onSort, corner, rows, onSight, content, active, onGo, onOpen, menu,
  editor, entry, end, isUpcoming = () => false, onSave, onCancel, onKeyDownCapture, saved, nothing,
}: GridProps) {
  const { columns, widths } = arrangement;
  const { count } = rows;
  const scroller = useRef<HTMLDivElement>(null);
  const setScroller = useCallback(
    (element: HTMLDivElement) => {
      scroller.current = element;
      return measure(element);
    },
    [measure],
  );
  const wantsFocus = useRef(true); // the user continues here with the keyboard
  const focused = useRef<Element | null>(null); // the element in the table that has the keyboard
  const shown = useRef<{ jump: LoadedRows["jump"] | null; index: number | null }>({ jump: null, index: null });
  const [, drawAgain] = useReducer((times: number) => times + 1, 0);
  const menuRow = useRef<Row | undefined>(undefined);
  const height = Math.round(ROW * scale);

  // Everything that depends on it is drawn by this component itself.
  // eslint-disable-next-line react-hooks/incompatible-library
  const list = useVirtualizer({
    count,
    getScrollElement: () => scroller.current,
    estimateSize: () => height,
    overscan: 12,
    scrollPaddingStart: height, // the headings
    scrollPaddingEnd: entry ? height + 6 : 0, // and the new entry lie above the rows
    rangeExtractor: (range) => {
      const drawn = defaultRangeExtractor(range);
      const kept = active.index !== null && active.index < count && !drawn.includes(active.index);
      return kept ? [...drawn, active.index ?? 0].sort((one, other) => one - other) : drawn;
    },
  });
  const { startIndex = 0, endIndex = 0 } = list.range ?? {};

  // Asks where the table is now, because it has perhaps just jumped to another place.
  useEffect(() => {
    if (count === 0 || scroller.current === null) return;
    const { scrollTop, clientHeight } = scroller.current;
    onSight(Math.floor(scrollTop / height), Math.floor((scrollTop + clientHeight) / height));
  });

  useImperativeHandle(ref, () => ({
    focus: () => {
      wantsFocus.current = true;
      drawAgain();
    },
  }));

  // Before the browser draws, so that no other rows flash up.
  useLayoutEffect(() => {
    const { jump, index } = shown.current;
    if (rows.isCurrent && rows.jump !== jump) {
      shown.current = { jump: rows.jump, index: active.index };
      if (rows.target === null) return;
      const isNear = rows.target >= startIndex - 1 && rows.target <= endIndex + 1;
      list.scrollToIndex(rows.target, { align: isNear ? "auto" : "center" });
    } else if (active.index !== index) {
      shown.current.index = active.index;
      if (active.index !== null) list.scrollToIndex(active.index);
    }
  });

  function focusActive() {
    const cell = scroller.current?.querySelector<HTMLElement>(`[data-cell="${nameOf(active)}"]`);
    // It is not drawn yet when the table has just appeared. Without any rows, there is nothing to wait for.
    wantsFocus.current = !cell && count > 0;
    if (!cell) focused.current = null;
    const field = cell?.querySelector<HTMLElement>("input, button") ?? cell;
    if (!field || field === document.activeElement) return;
    field.focus({ preventScroll: true });
    if (field instanceof HTMLInputElement) field.select(); // the next letter replaces the text, as after Tab
  }

  // The keyboard follows the active cell, also when the same entry has moved to another place, or when the element
  // with the keyboard has disappeared because other rows are shown.
  useLayoutEffect(() => {
    const { activeElement } = document;
    const isInside = activeElement !== null && scroller.current?.contains(activeElement);
    const cell = isInside ? cellOf(activeElement) : null;
    const isElsewhere = cell !== null && nameOf(cell) !== nameOf(active);
    // Its element is no longer there, or was moved, and a browser then takes the keyboard away without a word.
    const hasDisappeared = focused.current !== null && (!focused.current.isConnected || activeElement === document.body);
    if (wantsFocus.current || isElsewhere || hasDisappeared) focusActive();
  });

  /** Whether the row consists of fields. The one of the new entry does not while another row is edited. */
  const isEdited = (index: number | null) =>
    index === null ? entry !== undefined && !editor : index === active.index && editor !== undefined;

  function handleKey(event: KeyboardEvent) {
    const from = cellOf(event.target);
    if (from === null || event.defaultPrevented || event.nativeEvent.isComposing) return;
    const page = Math.max(1, Math.floor((scroller.current?.clientHeight ?? 0) / height) - 3);
    const extent = { count, columns: columns.map(({ id }) => id), page, hasEntry: entry !== undefined };
    const to = destination(from, event, extent, event.target instanceof HTMLInputElement);
    const row = from.index === null ? undefined : rows.at(from.index);
    // The user could have scrolled away with the mouse. The first key that means this row brings it back.
    const isMeant = to
      ? to.index === from.index
      : ["Enter", "F2", "Escape"].includes(event.key) || (isTyping(event) && !hasCommand(event));
    if (isMeant && from.index !== null) list.scrollToIndex(from.index);
    if (to) onGo(to);
    else if (opensMenu(event) && event.target instanceof Element) openMenu(event.target);
    else if (isEdited(from.index)) {
      if (event.key === "Enter") onSave?.();
      else if (event.key === "Escape") onCancel?.();
      else return;
    } else if (row === undefined) return;
    else if (event.key === "Enter" || event.key === "F2") {
      if (onOpen) onOpen(row, from.column);
      else if (event.target instanceof Element) openMenu(event.target);
    } else {
      if (isTyping(event) && !hasCommand(event)) onOpen?.(row, from.column, event); // the letter goes into the field
      return;
    }
    event.preventDefault();
  }

  /** Like a right-click there. */
  function openMenu(element: Element) {
    const { left, bottom } = element.getBoundingClientRect();
    const place = { bubbles: true, cancelable: true, clientX: left, clientY: bottom };
    element.dispatchEvent(new window.MouseEvent("contextmenu", place));
  }

  function handleClick(event: MouseEvent) {
    const button = event.target instanceof Element && event.target.closest("[data-menu]");
    if (button) {
      openMenu(button);
      return;
    }
    const to = cellOf(event.target);
    if (to === null || event.target instanceof HTMLInputElement) return;
    const row = to.index === null ? undefined : rows.at(to.index);
    const isSecond = to.index === active.index && to.column === active.column && !isEdited(to.index);
    if (isSecond && row) onOpen?.(row, to.column);
    else onGo(to);
  }

  /** A right-click also goes to the row that the menu is about. */
  function handleMenu(event: MouseEvent) {
    const button = event.target instanceof Element ? event.target.closest<HTMLElement>("[data-menu]") : null;
    const index = button ? Number.parseInt(button.dataset.menu ?? "", 10) : (cellOf(event.target)?.index ?? null);
    menuRow.current = index === null || event.target instanceof HTMLInputElement ? undefined : rows.at(index);
    if (index !== null && index !== active.index) onGo({ index, column: cellOf(event.target)?.column ?? active.column });
    // In a text, the browser shows its own menu, for example to paste something.
    if (menuRow.current === undefined) event.stopPropagation();
    else if (editor && index !== active.index) {
      event.preventDefault(); // the user is asked what becomes of the edited row
      event.stopPropagation();
    }
  }

  /** Copies the active cell, because a text in a cell cannot be marked with the keyboard. */
  function handleCopy(event: ClipboardEvent) {
    const isMarked = event.target instanceof HTMLInputElement || !document.getSelection()?.isCollapsed;
    const cell = event.target instanceof Element ? event.target.closest("[data-cell]") : null;
    if (isMarked || !cell) return;
    event.preventDefault();
    event.clipboardData.setData("text/plain", cell.textContent);
  }

  const template: CSSProperties = { display: "grid", gridTemplateColumns: `${widths} ${endWidth(entry !== undefined)}px` };
  return (
    <RightClickMenu items={() => (menuRow.current ? menu(menuRow.current) : [])} focus={focusActive}>
      <div
        ref={setScroller}
        role="grid"
        aria-label={label}
        aria-rowcount={count + 1 + (entry ? 1 : 0)}
        aria-colcount={columns.length + 1}
        // As high as its rows, so the new entry stands right below the last one. Many rows scroll.
        className="relative overflow-x-auto overflow-y-scroll rounded-md border border-slate-200 text-sm"
        style={{ minHeight: Math.min(count + 2, 8) * height + 8 }}
        onKeyDownCapture={onKeyDownCapture}
        onKeyDown={handleKey}
        onClick={handleClick}
        onContextMenuCapture={handleMenu}
        onCopy={handleCopy}
        onMouseDown={(event) => {
          // The keyboard moves only when the click is accepted. A half-typed row could still need an answer. A click on
          // a heading sorts, and the keyboard stays where it is.
          const isField = event.target instanceof HTMLInputElement;
          if (!isField && (event.target as Element).closest("[data-cell], [role=columnheader]")) event.preventDefault();
        }}
        onFocus={(event) => {
          if (!event.currentTarget.contains(event.target)) return; // the menu of the columns lies outside of the table
          focused.current = event.target;
          const to = cellOf(event.target);
          const isNew = nameOf(to ?? active) !== nameOf(active) || (count === 0 && rows.isCurrent);
          if (to && isEdited(to.index) && isNew) onGo(to);
        }}
        onBlur={() => {
          focused.current = null; // not reported for an element that disappears
        }}
      >
        <div className="w-max min-w-full">
          <div className="sticky top-0 z-20 w-full border-b border-slate-200 bg-slate-100" style={{ ...template, height }}>
            <Head arrangement={arrangement} sorting={sorting} onSort={onSort} corner={corner} />
          </div>
          <div className="relative w-full" style={{ height: list.getTotalSize() }}>
            {list.getVirtualItems().map(({ index, start }) => {
              const row = rows.at(index);
              const isActive = index === active.index;
              const isLater = row !== undefined && isUpcoming(row);
              const before = index === 0 ? undefined : rows.at(index - 1);
              return (
                <div
                  // An edited row can move, for example because an earlier entry is added. Its fields stay the same ones.
                  key={isActive && editor ? "edited" : index}
                  role="row"
                  aria-rowindex={index + 2}
                  aria-selected={isActive}
                  className={cn(
                    "group absolute inset-x-0 border-b border-slate-100 hover:bg-slate-50 aria-selected:bg-accent-soft",
                    isLater && "border-slate-200 bg-upcoming",
                    // The line between what has happened and what will.
                    sorting.column === "date" && row && before && isLater !== isUpcoming(before) && UPCOMING_LINE,
                    row !== undefined && row.transaction_id === saved && !isActive && "bg-emerald-50",
                    isActive && editor && "z-10 bg-white outline-2 outline-accent aria-selected:bg-white",
                  )}
                  style={{ ...template, top: start, height, lineHeight: `${height - 1}px` }}
                >
                  {isActive && editor ? (
                    <Fields index={index} columns={columns} cell={editor} end={end} />
                  ) : (
                    <PlainRow
                      row={row}
                      index={index}
                      columns={columns}
                      content={content}
                      activeColumn={isActive ? active.column : null}
                    />
                  )}
                </div>
              );
            })}
          </div>
          {entry && (
            <div
              key={entry.key}
              role="row"
              aria-rowindex={count + 2}
              aria-label="New entry"
              className="sticky bottom-0 z-20 w-full border-y-2 border-accent bg-entry"
              style={{ ...template, height: height + 6, lineHeight: `${height}px` }}
            >
              <Fields index={null} columns={columns} cell={entry.cell} end={editor ? null : end} />
            </div>
          )}
          {count === 0 && rows.isCurrent && <p className="p-3 text-slate-500">{nothing}</p>}
        </div>
      </div>
    </RightClickMenu>
  );
}

function Fields({ index, columns, cell, end }: {
  index: number | null; columns: readonly Column[]; cell: (column: Column) => ReactNode; end: ReactNode;
}) {
  return (
    <>
      {columns.map((column, place) => (
        <div
          key={column.id}
          role="gridcell"
          aria-colindex={place + 1}
          data-cell={nameOf({ index, column: column.id })}
          tabIndex={-1}
          className={cn(EDITED, column.isNumber && "text-right tabular-nums")}
        >
          {cell(column)}
        </div>
      ))}
      {/* In sight also if the table is wider than the window. */}
      <div role="gridcell" aria-colindex={columns.length + 1} className={cn("flex", end && "sticky right-0 bg-entry")}>
        {end}
      </div>
    </>
  );
}
