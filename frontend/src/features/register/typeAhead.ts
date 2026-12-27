import { type KeyboardEvent, useCallback, useEffect, useMemo, useRef } from "react";
import { hasCommand, isOwnCommand } from "../../lib/keys";

/** Until React has drawn what the last key has changed. */
const pause = () => new Promise((done) => setTimeout(done));

function write(field: HTMLInputElement, text: string, [start, end]: [number, number]) {
  field.setRangeText(text, start, end, "end");
  field.dispatchEvent(new Event("input", { bubbles: true }));
}

/** Presses a key again, and does what the browser would do with it in a field. */
function press(event: KeyboardEvent, table: Element, markAsAgain: (event: Event) => void) {
  const { key, code, ctrlKey, metaKey, altKey, shiftKey } = event;
  const again = new window.KeyboardEvent("keydown", {
    key, code, ctrlKey, metaKey, altKey, shiftKey, bubbles: true, cancelable: true,
  });
  markAsAgain(again);
  const isLeftToBrowser = (document.activeElement ?? document.body).dispatchEvent(again);
  const { activeElement: field } = document;
  if (!isLeftToBrowser) return;
  if (key === "Tab") {
    const stops = [...table.querySelectorAll<HTMLElement>("input, button, [tabindex]")].filter((one) => one.tabIndex === 0);
    const next = stops[stops.findIndex((one) => one === field) + (shiftKey ? -1 : 1)];
    next?.focus();
    if (next instanceof HTMLInputElement) next.select();
  } else if (field instanceof HTMLInputElement) {
    const [start, end] = [field.selectionStart ?? 0, field.selectionEnd ?? 0];
    if (key.length === 1 && !hasCommand(event)) write(field, key, [start, end]);
    else if (key === "Backspace") write(field, "", [start === end ? Math.max(0, start - 1) : start, end]);
  }
}

/** Keys that mean something only together with others, or belong to the browser, such as F5. */
const isOther = (event: KeyboardEvent) =>
  event.nativeEvent.isComposing || ["Shift", "Control", "Alt", "Meta", "AltGraph", "Dead", "CapsLock"].includes(event.key) ||
  (/^F\d+$/.test(event.key) && event.key !== "F2") || (hasCommand(event) && !isOwnCommand(event));

/** Keys that lead from the new entry to an older one, unless they choose one of the suggestions. */
const leadsUp = (event: KeyboardEvent) =>
  ["ArrowUp", "PageUp"].includes(event.key) || (hasCommand(event) && ["Home", "End"].includes(event.key))
    ? !(event.target instanceof Element && event.target.getAttribute("aria-expanded") === "true")
    : false;

/**
 * Someone who types quickly does not wait for the application. Keys that cannot be used yet are kept, and pressed
 * again when they can, so that nothing is lost and no text ends up in another field. This happens twice: a change
 * that is being saved must stay as it is, and nobody can go to an older entry before the entries are loaded.
 * If the change is refused, the keys are forgotten.
 */
export function useTypeAhead(isEditing: boolean, isLoaded: boolean) {
  const state = useRef({
    waitsFor: null as "saving" | "loading" | null, isReplaying: false, kept: [] as KeyboardEvent[], again: null as Event | null,
  });
  const table = useRef<Element | null>(null);

  const hold = useCallback(() => {
    state.current.waitsFor = "saving";
  }, []);
  const forget = useCallback(() => {
    Object.assign(state.current, { waitsFor: null, kept: [] });
  }, []);

  useEffect(() => {
    const now = state.current;
    const isOver = now.waitsFor === "saving" ? !isEditing : now.waitsFor === "loading" && isLoaded;
    if (!isOver) return;
    now.waitsFor = null;
    if (!now.isReplaying) void replay();

    async function replay() {
      now.isReplaying = true;
      await pause();
      // One of the keys can save the next change. The others wait again until that is done.
      const nextKey = () => (now.waitsFor === null ? now.kept.shift() : undefined);
      for (let key = nextKey(); key !== undefined && table.current?.isConnected; key = nextKey()) {
        press(key, table.current, (event) => { now.again = event; });
        await pause();
      }
      now.isReplaying = false;
      if (!table.current?.isConnected) now.kept = []; // the user has left in the meantime
    }
  }, [isEditing, isLoaded]);

  const onKeyDownCapture = useCallback((event: KeyboardEvent) => {
    const now = state.current;
    if (!isLoaded && now.waitsFor === null && leadsUp(event)) now.waitsFor = "loading";
    if (event.nativeEvent === now.again || (now.waitsFor === null && !now.isReplaying) || isOther(event)) return;
    event.preventDefault();
    event.stopPropagation();
    table.current = event.currentTarget;
    now.kept.push(event);
  }, [isLoaded]);

  return useMemo(() => ({ hold, forget, onKeyDownCapture }), [hold, forget, onKeyDownCapture]);
}
