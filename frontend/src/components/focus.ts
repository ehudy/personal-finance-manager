/**
 * Remembers where the keyboard is. The returned function brings it back there. If that row has disappeared since
 * then, because its account was deleted or archived, the keyboard continues at the menu of the next row.
 */
export function rememberFocus(): () => void {
  const element = document.activeElement;
  const menus: (Element | null)[] = [...document.querySelectorAll("main button[aria-haspopup=menu]")];
  const row = menus.indexOf(element);
  const others = row === -1 ? [] : [...menus.slice(row + 1), ...menus.slice(0, row).reverse()];
  return () => {
    // Something else has got it on purpose, for example the field with a mistake. A dialog around this one does not count.
    const { activeElement } = document;
    if (activeElement !== null && activeElement !== document.body && !activeElement.matches("[role=dialog]")) return;
    const target = [element, ...others].find((one) => one?.isConnected && one !== document.body);
    if (target instanceof HTMLElement) target.focus();
    else if (activeElement === document.body) document.querySelector("main")?.focus();
  };
}
