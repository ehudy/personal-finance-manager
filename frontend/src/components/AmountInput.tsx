import { Calculator as Icon } from "lucide-react";
import { Popover } from "radix-ui";
import { type KeyboardEvent, useLayoutEffect, useRef, useState } from "react";
import { cn } from "../lib/cn";
import { isTyping } from "../lib/keys";
import { formatMoney, readMoney } from "../lib/money";
import { Calculator } from "./Calculator";
import { hasReturned, type InputProps, isOnlyAway, OneLine } from "./inputs";

/** Commas make an amount easy to read, but would soon be in the wrong place if a digit is added. */
const withoutCommas = (text: string) => (/^-?\d{1,3}(,\d{3})+\.\d\d$/.test(text) ? text.replaceAll(",", "") : text);

export interface AmountOptions {
  currency?: string;
  /**
   * Whether the application has filled it in, for example from the last entry with a payee. A click then marks it, and
   * the next digit replaces it. Another click puts the cursor into it. An amount that the user has typed is never
   * marked by a click. Without this, everything counts as filled in that was not typed into this field.
   */
  isSuggested?: boolean | undefined;
  /** Where its button stands. The narrow field of a table has no room for it, and a filter needs none. */
  calculator?: "inside" | "beside" | "none";
}

/** An amount as the user types it. Read it with readMoney and the same currency, if there is only one. */
export function AmountInput({
  currency, isSuggested, calculator = "inside", className, onKeyDown, ...input
}: Omit<InputProps, "ref"> & AmountOptions) {
  const { value, onChange } = input;
  const element = useRef<HTMLInputElement>(null);
  const [isUntouched, setIsUntouched] = useState(false); // since the user came here
  const mouse = useRef({ hasChosen: false, marks: false }); // the field, with this click, and all of its text
  const typed = useRef<string | null>(null);
  const [calculation, setCalculation] = useState<string | null>(null); // with which the calculator has opened
  useLayoutEffect(() => {
    // Again, because the text without commas is another one.
    if (isUntouched && (!mouse.current.hasChosen || mouse.current.marks)) element.current?.select();
  }, [isUntouched]);

  function change(text: string) {
    typed.current = text;
    onChange(text);
  }

  function openCalculator(sign: string) {
    const reading = readMoney(value, currency);
    const start = "amount" in reading ? reading.amount : value.trim();
    setCalculation(start === "" ? "" : start + sign);
  }

  function closeCalculator(result?: string) {
    setCalculation(null);
    element.current?.focus();
    if (result !== undefined) change(result);
  }

  function handleKey(event: KeyboardEvent<HTMLInputElement>) {
    // None of them can be a part of an amount. A minus sign can.
    if (calculator !== "none" && isTyping(event) && ["=", "+", "*", "/"].includes(event.key)) {
      event.preventDefault();
      event.stopPropagation();
      openCalculator(event.key === "=" ? "" : event.key);
    } else onKeyDown?.(event);
  }

  const field = (
    <OneLine
      inputMode="decimal"
      {...input}
      ref={element}
      className={cn("text-right tabular-nums", className, calculator === "inside" && "pl-6")}
      value={isUntouched ? withoutCommas(value) : value}
      onKeyDown={handleKey}
      onChange={(text) => {
        setIsUntouched(false);
        change(text);
      }}
      onMouseDown={(event) => {
        mouse.current = {
          hasChosen: document.activeElement !== event.currentTarget, marks: isSuggested ?? typed.current !== value,
        };
      }}
      onClick={(event) => {
        const { selectionStart, selectionEnd } = event.currentTarget;
        const { hasChosen, marks } = mouse.current;
        // Safari puts the cursor there anyway. Whoever marks a part of the amount wants to change that part.
        if (hasChosen && marks && selectionStart === selectionEnd) event.currentTarget.select();
        mouse.current.hasChosen = false;
      }}
      onFocus={(event) => {
        if (hasReturned(event)) return;
        setIsUntouched(true);
        if (!mouse.current.hasChosen || mouse.current.marks) event.target.select();
      }}
      onBlur={(event) => {
        if (isOnlyAway(event)) return;
        mouse.current.hasChosen = false;
        setIsUntouched(false);
        const reading = readMoney(value, currency);
        const shown = "amount" in reading ? formatMoney(reading.amount) : value;
        if (typed.current === value) typed.current = shown;
        if (shown !== value) onChange(shown); // otherwise an explanation at this field would disappear
      }}
    />
  );
  if (calculator === "none") return field;
  return (
    // It is not modal, because that would add a style to the page, which the content policy forbids.
    <Popover.Root
      open={calculation !== null}
      onOpenChange={(isOpen) => {
        if (!isOpen) setCalculation(null); // the user clicked somewhere else, and goes on there
      }}
    >
      <Popover.Anchor asChild>
        <span className="group/amount relative block h-full w-full min-w-0">
          {field}
          <button
            type="button"
            tabIndex={-1}
            aria-label="Calculator"
            title="Calculator (=)"
            disabled={input.disabled}
            className={cn(
              "absolute flex w-6 items-center justify-center text-slate-500 hover:text-slate-900",
              calculator === "inside"
                ? "inset-y-0 left-0 opacity-0 group-focus-within/amount:opacity-100 group-hover/amount:opacity-100"
                : "inset-y-0.5 right-full mr-px hidden rounded border border-slate-300 bg-white shadow-xs group-focus-within/amount:flex",
            )}
            onMouseDown={(event) => {
              event.preventDefault(); // the cursor stays where it is
            }}
            onClick={(event) => {
              event.stopPropagation(); // for a table, it would only be a click on this cell
              element.current?.focus(); // so that the table knows which cell it belongs to
              openCalculator("");
            }}
          >
            <Icon aria-hidden="true" className="size-3.5" />
          </button>
        </span>
      </Popover.Anchor>
      {calculation !== null && (
        <Calculator
          start={calculation}
          onUse={closeCalculator}
          onCancel={() => {
            closeCalculator();
          }}
        />
      )}
    </Popover.Root>
  );
}
