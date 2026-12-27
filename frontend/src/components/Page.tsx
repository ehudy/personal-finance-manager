import { type ReactNode, useEffect } from "react";
import { cn } from "../lib/cn";
import { PageHelp } from "./help/HelpButton";

interface PageProps {
  title: string;
  /** Shown instead of the title, for example the name of an account. */
  heading?: ReactNode;
  /** The way to pages that belong to this one, right after the title. */
  tabs?: ReactNode;
  /** Where the user guide explains this page. */
  help?: string;
  actions?: ReactNode;
  /** The content uses the whole height of the window, and scrolls by itself. */
  fillsWindow?: boolean;
  children: ReactNode;
}

/** The title of the browser tab is general, because browsers keep it in their history. */
export function Page({ title, heading, tabs, help, actions, fillsWindow = false, children }: PageProps) {
  useEffect(() => {
    document.title = `${title} - Personal Finance Manager`;
  }, [title]);

  return (
    <div className={cn("px-6 pt-4", fillsWindow ? "flex h-full flex-col pb-3" : "pb-10")}>
      <header className={cn(fillsWindow ? "mb-1" : "mb-4", "flex min-h-8 shrink-0 flex-wrap items-center gap-x-4 gap-y-2")}>
        <div className={cn("flex min-w-0 items-center gap-1", !tabs && "mr-auto")}>
          <h1 className="min-w-0 text-xl font-semibold tracking-tight">{heading ?? title}</h1>
          {help !== undefined && <PageHelp place={help} />}
        </div>
        {tabs && <div className="mr-auto">{tabs}</div>}
        {actions}
      </header>
      {children}
    </div>
  );
}
