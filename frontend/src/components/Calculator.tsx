import { Popover } from "radix-ui";
import { type KeyboardEvent, useId, useLayoutEffect, useRef, useState } from "react";
import { calculate } from "../lib/calculate";
import { cn } from "../lib/cn";
import { formatMoney } from "../lib/money";
import { Button } from "./Button";
import { INPUT } from "./inputs";

/** In rows of four. */
const KEYS: readonly { text: string; name?: string }[] = [
  { text: "(", name: "Open bracket" }, { text: ")", name: "Close bracket" }, { text: "⌫", name: "Backspace" },
  { text: "÷", name: "Divide" },
  { text: "7" }, { text: "8" }, { text: "9" }, { text: "×", name: "Multiply" },
  { text: "4" }, { text: "5" }, { text: "6" }, { text: "−", name: "Subtract" },
  { text: "1" }, { text: "2" }, { text: "3" }, { text: "+", name: "Add" },
  { text: "C", name: "Clear" }, { text: "0" }, { text: ".", name: "Decimal point" }, { text: "=", name: "Equals" },
];

function Key({ text, name = text, onPress }: { text: string; name?: string; onPress: () => void }) {
  return (
    <Button size="small" tabIndex={-1} aria-label={name} className="px-0 text-base" onClick={onPress}>
      {text}
    </Button>
  );
}

interface CalculatorProps {
  /** The amount in the field, perhaps already with a sign behind it. */
  start: string;
  onUse: (amount: string) => void;
  onCancel: () => void;
}

/** Opens at a field for an amount, inside of a Popover.Root. The keyboard writes the calculation, and Enter uses it. */
export function Calculator({ start, onUse, onCancel }: CalculatorProps) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [text, setText] = useState(start);
  /** A finished amount is marked. As in every calculator, a digit replaces it, and a sign goes on with it. */
  const [finished, setFinished] = useState<string | null>(/\d$/.test(start) ? start : null);
  const [isRefused, setIsRefused] = useState(false); // the user wanted to use what has no result
  const result = calculate(text);
  const amount = "amount" in result ? result.amount : null;

  useLayoutEffect(() => {
    if (finished !== null && document.activeElement === input.current) input.current?.select();
  }, [finished]);

  function change(next: string) {
    if (next.includes("=")) {
      setIsRefused(amount === null);
      if (amount === null) return;
      setText(amount);
      setFinished(amount);
      return;
    }
    setIsRefused(false);
    setText(finished !== null && /^[-+*/×÷−]$/.test(next) ? finished + next : next);
    setFinished(null);
  }

  function finish() {
    if (amount === null) setIsRefused(true);
    else onUse(formatMoney(amount));
  }

  function press(key: string) {
    if (key === "C") change("");
    else if (key === "=") change(key);
    else write(key === "⌫" ? "" : key);
  }

  /** Writes where the cursor is, as if it had been typed. Nothing means that one letter is taken away. */
  function write(added: string) {
    const field = input.current;
    if (field === null) return;
    const [from, to] = [field.selectionStart ?? 0, field.selectionEnd ?? 0];
    field.setRangeText(added, added === "" && from === to ? Math.max(0, from - 1) : from, to, "end");
    field.dispatchEvent(new Event("input", { bubbles: true }));
  }

  function handleKey(event: KeyboardEvent) {
    // The table or the window around the field has keys of its own. Tab goes around in here.
    if (event.key !== "Tab") event.stopPropagation();
    if (event.key !== "Enter" || event.target !== input.current) return;
    event.preventDefault();
    finish();
  }

  return (
    <Popover.Portal>
      <Popover.Content
        aria-label="Calculator"
        align="end"
        sideOffset={3}
        collisionPadding={8}
        className="pointer-events-auto z-50 w-56 rounded-md border border-slate-200 bg-white p-2 text-sm shadow-lg outline-none"
        onOpenAutoFocus={(event) => {
          event.preventDefault();
          input.current?.focus();
          if (finished !== null) input.current?.select();
          else input.current?.setSelectionRange(text.length, text.length);
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
        }}
        onEscapeKeyDown={(event) => {
          event.preventDefault();
          onCancel();
        }}
      >
        <div
          onKeyDown={handleKey}
          onMouseDown={(event) => {
            if (event.target !== input.current) event.preventDefault(); // the cursor stays in the calculation
          }}
        >
          <input
            ref={input}
            type="text"
            inputMode="decimal"
            autoComplete="off"
            dir="ltr"
            aria-label="Calculation"
            aria-describedby={id}
            aria-invalid={isRefused}
            className={cn(INPUT, "h-8 text-right tabular-nums")}
            value={text}
            onChange={(event) => {
              change(event.target.value);
            }}
          />
          <p id={id} aria-live="polite" className={cn("my-1 min-h-10 text-right", isRefused ? "text-red-700" : "text-slate-600")}>
            {"problem" in result ? result.problem : (
              <>
                <span className="text-lg font-semibold text-slate-900 tabular-nums">= {formatMoney(result.amount)}</span>
                {result.isRounded && <span className="block">Rounded to two decimals</span>}
              </>
            )}
          </p>
          <div className="grid grid-cols-4 gap-1">
            {KEYS.map((key) => (
              <Key
                key={key.text}
                {...key}
                onPress={() => {
                  press(key.text);
                }}
              />
            ))}
          </div>
          <div className="mt-2 flex justify-end gap-2">
            <Button size="small" onClick={onCancel}>Cancel</Button>
            <Button size="small" look="primary" onClick={finish}>Use result</Button>
          </div>
        </div>
      </Popover.Content>
    </Popover.Portal>
  );
}
