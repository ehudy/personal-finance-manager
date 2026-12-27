/**
 * The look of every table: compact, with thin lines. The columns have the widths of their headings, whatever they
 * contain, so that nothing moves when the data changes. A heading without a width gets what is left.
 */
export const TABLE = "w-full table-fixed border-collapse border-b border-slate-200 text-sm";
export const HEAD = "border-y border-slate-200 bg-slate-100 px-2 py-1.5 text-left font-semibold text-slate-600";
/** The column with the button for the menu. */
export const HEAD_MENU = `${HEAD} w-10`;
/** Wide enough for every realistic amount, such as -₪99,999,999.99. */
export const HEAD_AMOUNT = "border-y border-slate-200 bg-slate-100 px-2 py-1.5 text-right font-semibold text-slate-600 w-36";
export const BODY_ROW = "border-b border-slate-100 hover:bg-accent-soft/60";
export const CELL = "px-2 py-1 align-top";
export const NUMBER = "text-right tabular-nums";
export const CELL_MENU = "text-right align-top";
