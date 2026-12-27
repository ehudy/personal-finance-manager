import { ArrowDown, ArrowUp } from "lucide-react";
import { type KeyboardEvent, type PointerEvent, type ReactNode, useRef, useState } from "react";
import { cn } from "../../lib/cn";
import { hasCommand } from "../../lib/keys";
import type { Arrangement } from "./arrangement";
import { type Column, type ColumnId, moved, type Sorting } from "./columns";

interface HeadProps {
  arrangement: Arrangement;
  sorting: Sorting;
  onSort: (column: Column) => void;
  /** Behind the last heading. */
  corner: ReactNode;
}

const WIDER = 10;

/**
 * The headings. A click sorts, dragging moves the column, and dragging its right edge changes its width. With the
 * keyboard: Enter sorts, Ctrl or Cmd and an arrow moves, and Shift and an arrow changes the width.
 */
export function Head({ arrangement: { table, columns }, sorting, onSort, corner }: HeadProps) {
  const [focused, setFocused] = useState<ColumnId | null>(null);
  /** The column that is dragged comes to the place of this one. */
  const [target, setTarget] = useState<{ id: ColumnId; isAfter: boolean } | null>(null);
  // With the target, because the mouse button can come up before the last movement is drawn.
  const drag = useRef({ start: 0, isDown: false, isMoving: false, target: null as ColumnId | null });
  const element = useRef<HTMLDivElement>(null);
  const headers = table.getHeaderGroups()[0]?.headers ?? [];
  const stop = columns.find(({ id }) => id === focused)?.id ?? columns[0]?.id; // Tab stops only once in the headings
  const cellAt = (place: number) => element.current?.children[place];
  const put = (id: ColumnId, to: ColumnId) => {
    table.setColumnOrder(moved(table.getAllLeafColumns().map((column) => column.id as ColumnId), id, to));
  };

  function handleKey(event: KeyboardEvent, column: Column, place: number) {
    const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
    const next = columns[place + step];
    if (event.key === "Enter" || event.key === " ") onSort(column);
    else if (step === 0) return;
    else if (event.shiftKey) {
      table.setColumnSizing((old) => ({ ...old, [column.id]: (old[column.id] ?? column.width) + step * WIDER }));
    } else if (next !== undefined && hasCommand(event)) {
      put(column.id, next.id); // the heading keeps the focus and takes it along
    } else {
      const cell = cellAt(place + step);
      if (cell instanceof HTMLElement) cell.focus();
    }
    event.preventDefault();
    event.stopPropagation();
  }

  function handleDrag(event: PointerEvent, from: number) {
    const { start, isDown, isMoving } = drag.current;
    if (!isDown || (!isMoving && Math.abs(event.clientX - start) < 5)) return;
    drag.current.isMoving = true;
    const over = columns.findIndex((_, place) => event.clientX < (cellAt(place)?.getBoundingClientRect().right ?? 0));
    const place = over === -1 ? columns.length - 1 : over;
    const column = place === from ? undefined : columns[place];
    drag.current.target = column?.id ?? null;
    setTarget(column ? { id: column.id, isAfter: place > from } : null);
  }

  return (
    <div ref={element} role="row" aria-rowindex={1} className="contents">
      {columns.map((column, place) => {
        const isSorted = sorting.column === column.id;
        const Arrow = sorting.descending ? ArrowDown : ArrowUp;
        const resize = headers.find(({ id }) => id === column.id)?.getResizeHandler();
        return (
          <div
            key={column.id}
            role="columnheader"
            aria-colindex={place + 1}
            {...(isSorted && { "aria-sort": sorting.descending ? "descending" : "ascending" })}
            tabIndex={column.id === stop ? 0 : -1}
            className={cn(
              "relative flex touch-none items-center gap-1 border-r border-slate-200 px-2 font-semibold text-slate-600",
              "outline-none select-none focus-visible:outline-2 focus-visible:-outline-offset-2",
              column.isNumber && "justify-end",
              column.isSortable && "cursor-pointer hover:bg-slate-200",
              target?.id === column.id && (target.isAfter ? "border-r-2 border-r-accent" : "border-l-2 border-l-accent"),
            )}
            onFocus={() => {
              setFocused(column.id);
            }}
            onKeyDown={(event) => {
              handleKey(event, column, place);
            }}
            onPointerDown={(event) => {
              drag.current = { start: event.clientX, isDown: event.button === 0, isMoving: false, target: null };
              if (event.button === 0) event.currentTarget.setPointerCapture(event.pointerId);
            }}
            onPointerMove={(event) => {
              handleDrag(event, place);
            }}
            onPointerUp={() => {
              drag.current.isDown = false;
              if (drag.current.target) put(column.id, drag.current.target);
              setTarget(null);
            }}
            onPointerCancel={() => {
              drag.current.isDown = false;
              setTarget(null);
            }}
            onClick={() => {
              if (!drag.current.isMoving) onSort(column); // a click also comes after dragging
              drag.current.isMoving = false;
            }}
          >
            <span className="truncate">{column.name}</span>
            {isSorted && <Arrow aria-hidden="true" className="size-3 shrink-0" />}
            <span
              data-resize={column.id}
              className="absolute inset-y-0 -right-1 z-10 w-2 cursor-col-resize touch-none hover:bg-accent/40"
              onPointerDown={(event) => {
                event.stopPropagation(); // otherwise the column would move
              }}
              onClick={(event) => {
                event.stopPropagation();
              }}
              onMouseDown={resize}
              onTouchStart={resize}
            />
          </div>
        );
      })}
      <div role="columnheader" aria-colindex={columns.length + 1}>
        {corner}
      </div>
    </div>
  );
}
