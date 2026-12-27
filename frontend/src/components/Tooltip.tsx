import { Tooltip as Radix } from "radix-ui";
import type { ReactElement } from "react";

export const TooltipProvider = Radix.Provider;

export function Tooltip({ text, children }: { text: string; children: ReactElement }) {
  return (
    <Radix.Root>
      <Radix.Trigger asChild>{children}</Radix.Trigger>
      <Radix.Portal>
        <Radix.Content sideOffset={4} className="z-60 rounded bg-slate-800 px-2 py-1 text-sm text-white shadow">
          {text}
        </Radix.Content>
      </Radix.Portal>
    </Radix.Root>
  );
}
