import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { cn } from "../lib/cn";
import { Tooltip } from "./Tooltip";

const styles = cva(
  "inline-flex shrink-0 items-center justify-center gap-1.5 rounded-md border font-medium whitespace-nowrap " +
    "disabled:opacity-50 aria-disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      look: {
        primary: "border-accent bg-accent text-white shadow-xs enabled:hover:border-accent-dark enabled:hover:bg-accent-dark",
        secondary: "border-slate-300 bg-white text-slate-700 shadow-xs enabled:hover:border-slate-400 enabled:hover:bg-slate-50",
        danger: "border-red-700 bg-red-700 text-white shadow-xs enabled:hover:bg-red-800",
        quiet: "border-transparent text-slate-500 enabled:hover:bg-slate-200/70 enabled:hover:text-slate-900",
      },
      size: { normal: "h-8 px-3.5", small: "h-7 px-2.5", icon: "size-7" },
    },
    defaultVariants: { look: "secondary", size: "normal" },
  },
);

interface ButtonProps extends ComponentProps<"button">, VariantProps<typeof styles> {
  /**
   * Its change is not finished yet. `useChange` ignores another click. Unlike a disabled button, it keeps the focus,
   * so the keyboard does not lose its place.
   */
  isBusy?: boolean;
}

export function Button({ look, size, className, type = "button", isBusy = false, ...props }: ButtonProps) {
  return (
    <button type={type} aria-disabled={isBusy || undefined} className={cn(styles({ look, size }), className)} {...props} />
  );
}

/** A button with only an icon. The label is its tooltip, and what a screen reader says. */
export function IconButton({ label, ...props }: ButtonProps & { label: string }) {
  return (
    <Tooltip text={label}>
      <Button look="quiet" size="icon" aria-label={label} {...props} />
    </Tooltip>
  );
}
