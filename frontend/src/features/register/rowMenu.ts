import { ArrowDown, ArrowRight, ArrowUp, Copy, Pencil, Repeat, Split, Trash2 } from "lucide-react";
import type { Row } from "../../api/client";
import type { MenuItem } from "../../components/Menu";
import { commandName } from "../../lib/keys";
import { quoted } from "../../lib/names";
import { type Sides, withoutBrackets } from "./sides";

/** The accounts in whose registers the entry appears, without the given one. */
export function registersOf({ entered_in, lines, trade }: Row, except?: number): number[] {
  const accounts = [
    entered_in, ...lines.map(({ account_id }) => account_id), trade?.account_id ?? null, trade?.to_account_id ?? null,
    trade?.fee_account_id ?? null,
  ];
  return [...new Set(accounts)].filter((id) => id !== null && id !== except) as number[];
}

interface Actions {
  edit: () => void;
  /** Only where a row can also be edited without the window. */
  split?: () => void;
  duplicate: () => void;
  /** Not while a statement is compared. */
  repeat?: () => void;
  /** Only where the order within a day can be seen, and not while the rows are sorted or filtered. */
  move?: ((step: -1 | 1) => void) | undefined;
  goTo: (accountId: number) => void;
  remove: () => void;
}

/** Everything that can be done with an entry. `shownIn` is the account whose register the user sees. */
export function rowMenu(row: Row, sides: Sides, shownIn: number | undefined, actions: Actions): MenuItem[] {
  const { edit, split, duplicate, repeat, move, goTo, remove } = actions;
  const show = registersOf(row, shownIn).map((id) => ({
    label: `Show in ${quoted(withoutBrackets(sides.name({ category_id: null, account_id: id })))}`,
    icon: ArrowRight,
    onSelect: () => {
      goTo(id);
    },
  }));
  if (row.kind === "opening_balance") return [{ label: "Edit the account ...", icon: Pencil, onSelect: edit }, ...show];
  const isStated = row.kind === "valuation"; // what an account was worth. It is always at the end of its day
  const isOnlyOnce = isStated || row.lines.some((line) => line.is_adjustment);
  const step = (label: string, icon: MenuItem["icon"], by: -1 | 1) => ({
    label,
    icon,
    onSelect: () => {
      move?.(by);
    },
  });
  return [
    { label: "Edit", icon: Pencil, keys: "Enter", onSelect: edit },
    ...(split && !row.trade && !isStated ? [{ label: "Split ...", icon: Split, keys: commandName("S"), onSelect: split }] : []),
    ...(isOnlyOnce ? [] : [{ label: "Duplicate", icon: Copy, onSelect: duplicate }]),
    ...(!repeat || row.trade || isOnlyOnce ? [] : [{ label: "Make recurring ...", icon: Repeat, onSelect: repeat }]),
    ...(move && !isStated ? [step("Move up within the day", ArrowUp, -1), step("Move down within the day", ArrowDown, 1)] : []),
    ...show,
    { label: "Delete ...", icon: Trash2, keys: commandName("D"), danger: true, onSelect: remove },
  ];
}
