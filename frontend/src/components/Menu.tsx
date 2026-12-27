import { EllipsisVertical, type LucideIcon } from "lucide-react";
import { ContextMenu, DropdownMenu } from "radix-ui";
import { type ReactNode, useLayoutEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { cn } from "../lib/cn";
import { IconButton } from "./Button";
import { rememberFocus } from "./focus";

export interface MenuItem {
  label: string;
  icon: LucideIcon;
  onSelect: () => void;
  danger?: boolean;
  /** The keys that do the same. */
  keys?: string;
  isDisabled?: boolean;
}

export const MENU = "z-50 min-w-44 rounded-md border border-slate-200 bg-white p-1 shadow-lg";
export const MENU_ITEM =
  "flex cursor-pointer items-center gap-2 rounded px-2.5 py-1 outline-none data-highlighted:bg-accent-soft " +
  "data-disabled:cursor-default data-disabled:opacity-50";

/** What is the same in both kinds of menus. `beforeSelect` brings the keyboard back to where the menu was opened. */
function Items({ of: Item, items, beforeSelect }: {
  of: typeof DropdownMenu.Item | typeof ContextMenu.Item;
  items: readonly MenuItem[];
  beforeSelect: () => void;
}) {
  return items.map(({ label, icon: Icon, onSelect, danger, keys, isDisabled = false }) => (
    <Item
      key={label}
      disabled={isDisabled}
      className={cn(MENU_ITEM, danger && "text-red-700")}
      onSelect={() => {
        // First back, because a dialog returns there when it closes. The dialog opens at once, before the menu
        // closes, so the next key already belongs to it.
        beforeSelect();
        flushSync(onSelect);
      }}
    >
      <Icon aria-hidden="true" className="size-4 shrink-0 opacity-70" />
      {label}
      {keys && <span className="ml-auto pl-6 text-sm opacity-75">{keys}</span>}
    </Item>
  ));
}

/** The actions for one thing, behind a button with three dots. */
export function Menu({ label, items }: { label: string; items: readonly MenuItem[] }) {
  const button = useRef<HTMLButtonElement>(null);
  const isChosen = useRef(false);

  useLayoutEffect(() => {
    const own = button.current;
    return () => {
      // The row disappears together with the focus, for example because its account was archived.
      if (own !== null && own === document.activeElement) queueMicrotask(rememberFocus());
    };
  }, []);

  return (
    // A modal menu would add a style to the page, which the content policy forbids.
    <DropdownMenu.Root modal={false}>
      <DropdownMenu.Trigger asChild>
        <IconButton ref={button} label={label}>
          <EllipsisVertical />
        </IconButton>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={2}
          className={MENU}
          onCloseAutoFocus={(event) => {
            if (isChosen.current) event.preventDefault(); // the focus is already where it belongs
            isChosen.current = false;
          }}
        >
          <Items
            of={DropdownMenu.Item}
            items={items}
            beforeSelect={() => {
              isChosen.current = true;
              button.current?.focus();
            }}
          />
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

interface RightClickMenuProps {
  /** Called when the menu opens. */
  items: () => readonly MenuItem[];
  /** Brings the keyboard to the thing that the menu is about. */
  focus: () => void;
  children: ReactNode;
}

/** The actions at the place of a right-click, or of the menu key. */
export function RightClickMenu({ items, focus, children }: RightClickMenuProps) {
  const [shown, setShown] = useState<readonly MenuItem[]>([]);
  const isChosen = useRef(false);
  return (
    <ContextMenu.Root
      modal={false}
      onOpenChange={(isOpen) => {
        if (isOpen) setShown(items());
      }}
    >
      <ContextMenu.Trigger asChild>{children}</ContextMenu.Trigger>
      <ContextMenu.Portal>
        <ContextMenu.Content
          className={MENU}
          onCloseAutoFocus={(event) => {
            if (isChosen.current) event.preventDefault();
            isChosen.current = false;
          }}
        >
          <Items
            of={ContextMenu.Item}
            items={shown}
            beforeSelect={() => {
              isChosen.current = true;
              focus();
            }}
          />
        </ContextMenu.Content>
      </ContextMenu.Portal>
    </ContextMenu.Root>
  );
}
