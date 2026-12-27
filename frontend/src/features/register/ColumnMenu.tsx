import { Check, Columns3 } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { IconButton } from "../../components/Button";
import { MENU, MENU_ITEM } from "../../components/Menu";
import type { Arrangement } from "./arrangement";
import type { Column } from "./columns";

interface ColumnMenuProps {
  all: readonly Column[];
  arrangement: Arrangement;
  /** The keyboard returns to the table. */
  onClose: () => void;
}

/** Behind the last heading: which columns are shown. It stays open, because often several of them are changed. */
export function ColumnMenu({ all, arrangement, onClose }: ColumnMenuProps) {
  return (
    <DropdownMenu.Root modal={false}>
      <DropdownMenu.Trigger asChild>
        <IconButton label="Columns" className="h-full w-full rounded-none">
          <Columns3 />
        </IconButton>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={2}
          className={MENU}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            if (document.activeElement === document.body) onClose(); // the user did not click on another field
          }}
        >
          {all.map(({ id, name }) => (
            <DropdownMenu.CheckboxItem
              key={id}
              className={MENU_ITEM}
              checked={arrangement.isShown(id)}
              onCheckedChange={(isShown) => {
                arrangement.show(id, isShown);
              }}
              onSelect={(event) => {
                event.preventDefault();
              }}
            >
              <span className="size-4 shrink-0">
                <DropdownMenu.ItemIndicator>
                  <Check aria-hidden="true" className="size-4" />
                </DropdownMenu.ItemIndicator>
              </span>
              {name}
            </DropdownMenu.CheckboxItem>
          ))}
          <DropdownMenu.Separator className="my-1 border-t border-slate-200" />
          <DropdownMenu.Item className={MENU_ITEM} onSelect={arrangement.reset}>
            <span className="size-4 shrink-0" />
            Usual columns and widths
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
