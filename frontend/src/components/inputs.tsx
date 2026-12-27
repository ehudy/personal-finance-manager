import type { ComponentProps, FocusEvent } from "react";
import { cn } from "../lib/cn";

export const INPUT =
  "w-full rounded-md border border-edge bg-white px-2 placeholder:text-slate-500 aria-invalid:border-red-600 " +
  "hover:border-slate-500 focus:border-accent focus:outline-2 focus:-outline-offset-1 focus:outline-accent disabled:bg-slate-100 disabled:text-slate-500";

export type InputProps = Omit<ComponentProps<"input">, "value" | "onChange"> & {
  value: string;
  onChange: (value: string) => void;
};

/**
 * An input for one line. It has no maximum length, because a browser would cut a longer text without a word. The
 * server explains the limit. A browser also removes line breaks while pasting: two rows of a spreadsheet, 350 and
 * 4650, would become the amount 3504650. Here, line breaks become spaces.
 */
export function OneLine({ value, onChange, className, ...attributes }: InputProps) {
  return (
    <input
      type="text"
      autoComplete="off"
      {...attributes}
      className={cn(INPUT, "h-8", className)}
      value={value}
      onChange={(event) => {
        onChange(event.target.value);
      }}
      onPaste={(event) => {
        const pasted = event.clipboardData.getData("text").trim();
        if (!/[\r\n]/.test(pasted)) return;
        event.preventDefault();
        const input = event.currentTarget;
        const [start, end] = [input.selectionStart ?? 0, input.selectionEnd ?? input.value.length];
        input.setRangeText(pasted.replace(/\s*[\r\n]\s*/g, " "), start, end, "end");
        input.dispatchEvent(new Event("input", { bubbles: true }));
      }}
    />
  );
}

/** For a list to choose from. */
export const SELECT = `${INPUT} h-8 select-arrow pr-7`;

/** The field that had the cursor when the user went to another window. */
let left: Element | null = null;
window.addEventListener("blur", () => {
  left = document.activeElement;
});

/** The user went to another window. The cursor is still in the field, so nothing is finished yet. */
export const isOnlyAway = (event: FocusEvent) => document.activeElement === event.target;

/** They came back, and go on typing where they were. Otherwise, the text of a field is marked, to be replaced. */
export function hasReturned(event: FocusEvent): boolean {
  const isSame = event.target === left;
  left = null;
  return isSame;
}

/** Fills in a text. If the user is already in its field, it is marked, as if they had come there afterwards. */
export function fillingIn(update: () => void) {
  const { activeElement: field } = document;
  const before = field instanceof HTMLInputElement ? field.value : null;
  update();
  if (field instanceof HTMLInputElement && field === document.activeElement && field.value !== before) field.select();
}
