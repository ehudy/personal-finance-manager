import type { ReactNode } from "react";
import { cn } from "../lib/cn";

interface SectionProps {
  title: string;
  actions?: ReactNode;
  /** For a table with many columns. Text is easier to read in short lines. */
  isWide?: boolean;
  children: ReactNode;
}

/** A part of a page with its own title. */
export function Section({ title, actions, isWide = false, children }: SectionProps) {
  return (
    <section className={cn("mb-8", !isWide && "max-w-4xl")}>
      <div className="mb-2 flex min-h-8 items-center justify-between gap-4">
        <h2 className="text-base font-semibold">{title}</h2>
        {actions}
      </div>
      {children}
    </section>
  );
}
