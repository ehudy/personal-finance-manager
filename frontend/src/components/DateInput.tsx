import { Popover } from "radix-ui";
import { type KeyboardEvent, useState } from "react";
import { cn } from "../lib/cn";
import { formatDay, moveDay, moveMonth, readDay, today } from "../lib/dates";
import { letterOf } from "../lib/keys";
import { Calendar } from "./Calendar";
import { hasReturned, type InputProps, isOnlyAway, OneLine } from "./inputs";

/** What a key makes of a complete date. In an unfinished date such as "5-1", a minus sign separates day and month. */
export function dateAfterKey(value: string, event: KeyboardEvent): string | null {
  if (event.ctrlKey || event.metaKey || event.altKey) return null;
  const isComplete = /^\d\d\/\d\d\/\d{4}$/.test(value);
  const from = value === "" ? today() : isComplete ? readDay(value) : null;
  const moved = from === null ? null : moveDay(from, letterOf(event));
  return moved === null ? null : formatDay(moved);
}

/** While the calendar is open, these keys go through its weeks and months. */
function dayInCalendar(day: string, key: string): string | null {
  switch (key) {
    case "ArrowUp":
      return moveDay(day, "-", day, 7);
    case "ArrowDown":
      return moveDay(day, "+", day, 7);
    case "PageUp":
      return moveMonth(day, -1);
    case "PageDown":
      return moveMonth(day, 1);
    default:
      return null;
  }
}

/** Where the mouse was pressed the last time. A row of a table becomes fields only after a double click. */
let pressed = { x: -1, y: -1, at: -1000 };
window.addEventListener("pointerdown", ({ clientX, clientY, timeStamp }) => {
  pressed = { x: clientX, y: clientY, at: timeStamp };
}, true);

function isUnderMouse(element: Element, now: number): boolean {
  const { left, right, top, bottom } = element.getBoundingClientRect();
  return now - pressed.at < 700 && pressed.x > left && pressed.x < right && pressed.y > top && pressed.y < bottom;
}

/**
 * A date as the user types it. Read it with readDay. The keys + - T M H Y R work like in Quicken. A click opens a
 * calendar below the field, and so does Alt with the arrow down. The cursor stays in the field all the time.
 */
export function DateInput({ className, onKeyDown, ...input }: InputProps) {
  const { value, onChange } = input;
  const [isOpen, setIsOpen] = useState(false);
  /** The month to which the user has gone in the calendar, until the date changes. */
  const [gone, setGone] = useState<{ to: string; from: string } | null>(null);
  const day = readDay(value);

  function open() {
    setGone(null);
    setIsOpen(true);
  }

  function handleKey(event: KeyboardEvent<HTMLInputElement>) {
    const moved = dateAfterKey(value, event);
    const inCalendar = isOpen && !event.altKey ? dayInCalendar(day ?? today(), event.key) : null;
    if (moved !== null || inCalendar !== null) onChange(moved ?? formatDay(inCalendar ?? ""));
    else if (event.altKey && event.key === "ArrowDown") open();
    else if (isOpen && (event.key === "Escape" || (event.altKey && event.key === "ArrowUp"))) setIsOpen(false);
    else {
      if (event.key === "Enter") setIsOpen(false); // and it does what it always does
      onKeyDown?.(event);
      return;
    }
    event.preventDefault();
    event.stopPropagation();
  }

  return (
    // It is not modal, because that would add a style to the page, which the content policy forbids.
    <Popover.Root open={isOpen}>
      <Popover.Anchor asChild>
        <OneLine
          inputMode="numeric"
          placeholder="DD/MM/YYYY"
          {...input}
          className={cn("tabular-nums", className)}
          onKeyDown={handleKey}
          onClick={() => {
            if (!isOpen) open();
          }}
          onFocus={(event) => {
            if (hasReturned(event)) return;
            event.target.select();
            if (isUnderMouse(event.target, event.timeStamp)) open();
          }}
          onBlur={(event) => {
            if (isOnlyAway(event)) return;
            setIsOpen(false);
            const shown = day === null ? value : formatDay(day);
            if (shown !== value) onChange(shown);
          }}
        />
      </Popover.Anchor>
      <Popover.Portal>
        <Popover.Content
          role="group"
          aria-label="Calendar"
          align="start"
          sideOffset={3}
          collisionPadding={8}
          className="pointer-events-auto z-50 rounded-md border border-slate-200 bg-white p-1 shadow-lg outline-none"
          onMouseDown={(event) => {
            event.preventDefault(); // the cursor stays in the field
          }}
          onOpenAutoFocus={(event) => {
            event.preventDefault();
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
          }}
          onEscapeKeyDown={(event) => {
            event.preventDefault();
          }}
          onInteractOutside={(event) => {
            event.preventDefault();
          }}
        >
          <Calendar
            chosen={day}
            month={gone?.from === value ? gone.to : (day ?? today())}
            onMonth={(to) => {
              setGone({ to, from: value });
            }}
            onChoose={(chosen) => {
              setIsOpen(false);
              onChange(formatDay(chosen));
            }}
          />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
