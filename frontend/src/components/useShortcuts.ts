import { useEffect, useLayoutEffect, useRef } from "react";

interface Shortcut {
  fits: (event: KeyboardEvent) => boolean;
  run: () => void;
}

/**
 * Keys that work on the whole page, wherever the keyboard is. The browser never does with them what it usually would,
 * such as saving the page. While a dialog is open, they do nothing, because it covers the page.
 */
export function useShortcuts(shortcuts: readonly Shortcut[]) {
  const latest = useRef(shortcuts);
  useLayoutEffect(() => {
    latest.current = shortcuts;
  });
  useEffect(() => {
    const listener = (event: KeyboardEvent) => {
      const shortcut = latest.current.find(({ fits }) => fits(event));
      if (shortcut === undefined) return;
      event.preventDefault();
      if (document.querySelector("[role=dialog]") === null) shortcut.run();
    };
    window.addEventListener("keydown", listener);
    return () => {
      window.removeEventListener("keydown", listener);
    };
  }, []);
}
