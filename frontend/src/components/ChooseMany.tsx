import { Check, ChevronDown } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { Button } from "./Button";
import { MENU, MENU_ITEM } from "./Menu";
import { cn } from "../lib/cn";

export interface Group {
  name: string;
  options: readonly { id: number; name: string; isPart?: boolean }[];
}

/** A list in which several things can be chosen. Without a choice, it means all of them. */
export function ChooseMany({ label, all, several, groups, chosen, onChange }: {
  label: string; all: string;
  /** Such as "accounts", for "3 accounts". */
  several: string;
  groups: readonly Group[]; chosen: readonly number[] | null; onChange: (chosen: number[] | null) => void;
}) {
  const options = groups.flatMap((group) => group.options);
  const first = options.find(({ id }) => id === chosen?.[0]);
  const text = chosen === null ? all : chosen.length === 1 && first ? first.name : `${chosen.length} ${several}`;
  return (
    <DropdownMenu.Root modal={false}>
      <DropdownMenu.Trigger asChild>
        <Button aria-label={`${label}: ${text}`} className="max-w-52 justify-between border-edge px-2 font-normal shadow-none">
          <bdi className="truncate">{text}</bdi>
          <ChevronDown aria-hidden="true" />
        </Button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="start"
          sideOffset={2}
          collisionPadding={8}
          className={cn(MENU, "max-h-(--radix-dropdown-menu-content-available-height) max-w-96 overflow-y-auto")}
        >
          <DropdownMenu.CheckboxItem
            className={cn(MENU_ITEM, "pl-8")}
            checked={chosen === null}
            onSelect={() => {
              onChange(null);
            }}
          >
            {chosen === null && <Check aria-hidden="true" className="absolute left-3 size-4 text-accent" />}
            {all}
          </DropdownMenu.CheckboxItem>
          {groups.map(({ name, options: own }) => own.length > 0 && (
            <DropdownMenu.Group key={name}>
              <DropdownMenu.Label className="mt-1 border-t border-slate-200 px-2.5 pt-1.5 pb-0.5 text-sm font-semibold text-slate-600">
                <bdi>{name}</bdi>
              </DropdownMenu.Label>
              {own.map(({ id, name: option, isPart }) => {
                const isChosen = chosen?.includes(id) ?? false;
                return (
                  <DropdownMenu.CheckboxItem
                    key={id}
                    className={cn(MENU_ITEM, "pl-8", isPart && "pl-12")}
                    checked={isChosen}
                    onSelect={(event) => {
                      event.preventDefault(); // it stays open for the next one
                      const next = isChosen ? (chosen ?? []).filter((one) => one !== id) : [...(chosen ?? []), id];
                      onChange(next.length === 0 ? null : next);
                    }}
                  >
                    {isChosen && <Check aria-hidden="true" className="absolute left-3 size-4 text-accent" />}
                    <bdi className="min-w-0 break-words">{option}</bdi>
                  </DropdownMenu.CheckboxItem>
                );
              })}
            </DropdownMenu.Group>
          ))}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
