import {
  columnOrderingFeature, columnResizingFeature, columnSizingFeature, columnVisibilityFeature, functionalUpdate,
  type RowData, type Table, tableFeatures, type Updater, useTable,
} from "@tanstack/react-table";
import { useMemo } from "react";
import { type Column, type ColumnId, type Layout, standardLayout, visibleColumns, widthsFor } from "./columns";

const features = tableFeatures({
  columnOrderingFeature, columnSizingFeature, columnResizingFeature, columnVisibilityFeature,
});
const NOTHING: RowData[] = []; // the library manages only the columns
const NARROWEST = 30;
const WIDEST = 1000;

export interface Arrangement {
  table: Table<typeof features, RowData>;
  /** The columns in their order, without those that are hidden. The same list as long as nothing changes. */
  columns: readonly Column[];
  /** Their widths, for a grid of the browser. */
  widths: string;
  isShown: (id: ColumnId) => boolean;
  /** Changes nothing if it would hide the last one. */
  show: (id: ColumnId, isShown: boolean) => void;
  reset: () => void;
}

/**
 * Order, width and visibility of the columns. `layout` is what the user has chosen, or null for the usual one, and
 * `space` is the width that there is for them.
 */
export function useArrangement(
  all: readonly Column[], layout: Layout | null, onChange: (layout: Layout | null) => void, space: number, scale: number,
): Arrangement {
  const usual = useMemo(() => standardLayout(all), [all]);
  const current = layout ?? usual;
  const columns = useMemo(() => visibleColumns(all, current), [all, current]);
  const definitions = useMemo(
    () => all.map(({ id }) => ({ id, header: id, minSize: NARROWEST, maxSize: WIDEST })),
    [all],
  );
  const sizes: Record<string, number> = { ...widthsFor(columns, space, scale), ...current.widths };

  const table = useTable({
    features,
    columns: definitions,
    data: NOTHING,
    columnResizeMode: "onChange",
    state: {
      columnOrder: [...current.order],
      columnVisibility: Object.fromEntries(current.hidden.map((id) => [id, false])),
      columnSizing: sizes,
    },
    onColumnOrderChange: (updater: Updater<string[]>) => {
      onChange({ ...current, order: functionalUpdate(updater, [...current.order]) as ColumnId[] });
    },
    onColumnSizingChange: (updater: Updater<Record<string, number>>) => {
      const changed = Object.entries(functionalUpdate(updater, sizes));
      onChange({
        ...current,
        widths: Object.fromEntries(
          changed.map(([id, width]) => [id, Math.min(WIDEST, Math.max(NARROWEST, Math.round(width)))]),
        ),
      });
    },
  });
  const isShown = (id: ColumnId) => columns.some((column) => column.id === id);
  return {
    table,
    columns,
    widths: columns.map(({ id }) => `${table.getColumn(id)?.getSize() ?? 0}px`).join(" "),
    isShown,
    show: (id, shouldShow) => {
      if (shouldShow === isShown(id) || (!shouldShow && columns.length === 1)) return;
      onChange({
        ...current,
        hidden: shouldShow ? current.hidden.filter((one) => one !== id) : [...current.hidden, id],
      });
    },
    reset: () => {
      onChange(null);
    },
  };
}
