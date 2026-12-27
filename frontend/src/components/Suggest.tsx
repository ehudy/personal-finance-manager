import { Popover } from "radix-ui";
import { type KeyboardEvent, useEffect, useId, useRef, useState } from "react";
import { cn } from "../lib/cn";
import { isCommand } from "../lib/keys";
import { hasReturned, type InputProps, isOnlyAway, OneLine } from "./inputs";

export interface Suggestion {
  key: string | number;
  text: string;
  /** Something to tell it apart from others, in small letters behind it. */
  note?: string | undefined;
  /** It is highlighted now, so it will probably be chosen. */
  prepare?: () => void;
  choose: () => void;
  /** It opens something. That never happens only because the user leaves the field. */
  isCommand?: boolean;
  /** A command that Tab takes too. The keyboard then does not go on to the next field, because a window opens. */
  opensWindow?: boolean;
}

export interface Suggestions {
  list: readonly Suggestion[];
  /** Whether the first one is taken when the user leaves the field. Otherwise only what was chosen with a key. */
  isFirstTaken: boolean;
}

interface SuggestProps extends InputProps {
  /** Called only while the list is open. The text is empty as long as the user has not typed, to show everything. */
  find: (typed: string) => Suggestions;
  /** Where the arrow keys have another meaning, the list opens only with Alt and the arrow. */
  arrowsBelongToTable?: boolean;
  /** Opens the list at once if there is no text yet. */
  opensWhenEmpty?: boolean;
}

const NOTHING: Suggestions = { list: [], isFirstTaken: false };
/** Longer lists are slow, and nobody reads them. Typing one more letter is faster. */
const MOST_SHOWN = 100;

/**
 * An input that suggests what is known. The highlighted suggestion is taken with Enter, with a click, or by leaving
 * the field. Esc closes the list and keeps what was typed.
 */
export function Suggest({
  find, arrowsBelongToTable = false, opensWhenEmpty = false, onChange, onKeyDown, ...input
}: SuggestProps) {
  const id = useId();
  const [open, setOpen] = useState<{ hasTyped: boolean; index: number | null } | null>(null);
  const list = useRef<HTMLUListElement>(null);

  const { list: all, isFirstTaken } = open === null ? NOTHING : find(open.hasTyped ? input.value : "");
  const shown = all.slice(0, MOST_SHOWN);
  const index = open?.index ?? (isFirstTaken && open?.hasTyped ? 0 : -1);
  const highlighted = shown[index];
  const isShown = open !== null && shown.length > 0;

  useEffect(() => {
    if (highlighted === undefined) return;
    list.current?.children[index]?.scrollIntoView({ block: "nearest" });
    highlighted.prepare?.();
    // Only when another one is highlighted, and not whenever the list is made again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [highlighted?.key]);

  function choose(suggestion: Suggestion) {
    setOpen(null);
    suggestion.choose();
  }

  function handleKey(event: KeyboardEvent<HTMLInputElement>) {
    const isArrow = event.key === "ArrowDown" || event.key === "ArrowUp";
    if (isArrow && (isShown || event.altKey || !arrowsBelongToTable)) {
      event.preventDefault();
      event.stopPropagation();
      const step = event.key === "ArrowDown" ? 1 : -1;
      if (!isShown) setOpen({ hasTyped: false, index: null });
      else if (index === -1) setOpen({ ...open, index: step === 1 ? 0 : shown.length - 1 });
      else setOpen({ ...open, index: (index + step + shown.length) % shown.length });
    } else if (event.key === "Enter" && isShown && highlighted) {
      event.preventDefault();
      event.stopPropagation();
      choose(highlighted);
    } else if (event.key === "Tab" && isShown && highlighted && (!highlighted.isCommand || highlighted.opensWindow)) {
      // At once, and not when the field is left: the choice can change which field is the next one.
      if (highlighted.opensWindow) event.preventDefault();
      choose(highlighted);
    } else if (event.key === "Escape" && isShown) {
      event.preventDefault();
      event.stopPropagation();
      setOpen(null);
    } else {
      // A window opens for the same entry. It has to show what leaving the field would have taken.
      if (isCommand(event, "S") && isShown && highlighted && !highlighted.isCommand) choose(highlighted);
      onKeyDown?.(event);
    }
  }

  return (
    // It is not modal, because that would add a style to the page, which the content policy forbids.
    <Popover.Root open={isShown}>
      <Popover.Anchor asChild>
        <OneLine
          dir="auto"
          {...input}
          role="combobox"
          aria-expanded={isShown}
          aria-autocomplete="list"
          {...(isShown && { "aria-controls": id })}
          {...(highlighted && { "aria-activedescendant": `${id}-${index}` })}
          onChange={(text) => {
            setOpen({ hasTyped: true, index: null });
            onChange(text);
          }}
          onKeyDown={handleKey}
          onClick={() => {
            if (open === null) setOpen({ hasTyped: false, index: null });
          }}
          onFocus={(event) => {
            if (hasReturned(event)) return;
            event.target.select();
            if (opensWhenEmpty && input.value === "") setOpen({ hasTyped: false, index: null });
          }}
          onBlur={(event) => {
            if (isOnlyAway(event)) return;
            if (isShown && highlighted && !highlighted.isCommand) choose(highlighted);
            else setOpen(null);
          }}
        />
      </Popover.Anchor>
      <Popover.Portal>
        <Popover.Content
          role="presentation"
          align="start"
          sideOffset={2}
          collisionPadding={8}
          className={cn(
            "pointer-events-auto z-50 max-w-120 min-w-(--radix-popover-trigger-width) rounded-md border border-slate-200",
            "bg-white p-1 text-sm shadow-lg outline-none",
          )}
          onMouseDown={(event) => {
            event.preventDefault(); // the cursor stays in the input, also after a click beside the suggestions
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
          <ul ref={list} id={id} role="listbox" aria-label="Suggestions" className="max-h-64 overflow-y-auto">
            {shown.map((suggestion, at) => (
              <li
                key={suggestion.key}
                id={`${id}-${at}`}
                role="option"
                aria-selected={at === index}
                className="cursor-pointer rounded px-2 py-1 hover:bg-slate-100 aria-selected:bg-accent aria-selected:text-white"
                onClick={() => {
                  choose(suggestion);
                }}
              >
                <bdi>{suggestion.text}</bdi>
                {suggestion.note && <span className="ml-2 opacity-70">{suggestion.note}</span>}
              </li>
            ))}
          </ul>
          {all.length > shown.length && (
            <p className="border-t border-slate-200 px-2 pt-1 text-slate-500">
              {all.length - shown.length} more. Type to find them.
            </p>
          )}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
