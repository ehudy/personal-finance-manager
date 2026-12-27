import type { View } from "../../api/client";
import type { ColumnId, Sorting } from "./columns";

/** What is searched for. The rest of a view is its order. */
export type Conditions = Omit<View, "sort" | "descending">;

/** The same order with other conditions. */
export const withConditions = ({ sort, descending }: View, conditions: Conditions): View => ({
  ...conditions, ...(sort && { sort }), ...(descending && { descending }),
});

export function isFiltered({ sort, descending, ...conditions }: View): boolean {
  return Object.keys(conditions).length > 0;
}

/** How the rows are sorted. Without a column, "descending" turns the usual order around. */
export const sortingOf = ({ sort, descending = false }: View, usual: Sorting): Sorting =>
  sort ? { column: sort, descending } : { column: usual.column, descending: descending !== usual.descending };

/** A click on a heading sorts by it, a second one turns the order around, and the next one ends it. */
export function sortedBy({ sort, descending, ...conditions }: View, id: ColumnId, usual: Sorting): View {
  if (id === usual.column) return sort || descending ? conditions : { ...conditions, descending: true };
  if (sort !== id) return { ...conditions, sort: id as NonNullable<View["sort"]> };
  return descending ? conditions : { ...conditions, sort, descending: true };
}
