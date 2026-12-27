import { useQueryClient, useSuspenseQuery } from "@tanstack/react-query";
import { Menu as MenuIcon } from "lucide-react";
import { Suspense, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Outlet, useLocation } from "react-router";
import { ApiProblem, takeNews } from "../api/client";
import { statusQuery } from "../api/queries";
import { Button } from "../components/Button";
import { DialogHost } from "../components/dialogs";
import { LeavingHost } from "../components/leaving";
import { Notices, notify } from "../components/Notices";
import { TooltipProvider } from "../components/Tooltip";
import { BackupReminder } from "../features/backup/Reminder";
import { RecurringReminder } from "../features/recurring/Reminder";
import { cn } from "../lib/cn";
import { DemoBanner } from "./DemoBanner";
import { Sidebar } from "./Sidebar";
import { WhenUnused } from "./WhenUnused";

/** Why some of the data on the screen could not be loaded again, so that nobody trusts old balances. */
function useOutdated(): Error | null {
  const cache = useQueryClient().getQueryCache();
  return useSyncExternalStore(
    (notice) => cache.subscribe(notice),
    () => cache.getAll().find(({ state }) => state.status === "error" && state.data !== undefined)?.state.error ?? null,
  );
}

/** Messages that concern the whole application. They leave the page as it is, so nothing that was typed is lost. */
function Banners() {
  const { data: status } = useSuspenseQuery(statusQuery);
  const problem = useOutdated();
  return (
    <>
      {status.environment === "demo" && <DemoBanner />}
      {(status.environment === "development" || status.environment === "test") && (
        <p className="border-b border-amber-200 bg-amber-50 px-4 py-0.5 text-center text-sm text-amber-900">
          This is the {status.environment} version. It does not contain your real data.
        </p>
      )}
      {/* It is always there, so that a screen reader also reads it while a dialog hides the rest of the page. */}
      <div aria-live="assertive">
        {problem && (
          <p className="bg-red-700 px-4 py-1.5 text-center text-white">
            {problem instanceof ApiProblem ? `${problem.message} ${problem.advice}` : "Something went wrong."} What you
            see may be out of date.
          </p>
        )}
      </div>
      <RecurringReminder />
      <BackupReminder />
    </>
  );
}

/** After going to another page, the keyboard continues in its content, and not in front of the whole sidebar. */
function useContent() {
  const content = useRef<HTMLElement>(null);
  const { pathname } = useLocation();
  const shown = useRef("/"); // from here, the first page is opened
  useEffect(() => {
    const before = shown.current;
    shown.current = pathname;
    if (before === "/" || before === pathname || content.current === null) return;
    content.current.scrollTop = 0;
    // A register has already put the cursor into the row for the next entry.
    if (!content.current.contains(document.activeElement)) content.current.focus();
  }, [pathname]);
  return content;
}

/** What surrounds every page. */
export function Shell() {
  const [isOpen, setIsOpen] = useState(false); // the sidebar, in a narrow window
  const content = useContent();
  useEffect(() => {
    const news = takeNews();
    if (news !== null) notify(news);
  }, []);

  return (
    <TooltipProvider delayDuration={400}>
      <LeavingHost>
        <DialogHost>
          <div className="flex h-dvh flex-col">
            <Button
              className="absolute top-1 left-1 z-50 not-focus:sr-only"
              onClick={() => {
                content.current?.focus();
              }}
            >
              Skip to the content
            </Button>
            <Banners />
            <div className="border-b border-slate-200 bg-slate-50 p-1 wide:hidden">
              <Button
                look="quiet"
                aria-expanded={isOpen}
                onClick={() => {
                  setIsOpen(!isOpen);
                }}
              >
                <MenuIcon aria-hidden="true" />
                Menu
              </Button>
            </div>
            <div className="relative flex min-h-0 flex-1">
              <aside
                className={cn(
                  "w-80 max-w-full shrink-0 overflow-y-auto border-r border-slate-200 bg-slate-50",
                  "max-wide:absolute max-wide:inset-y-0 max-wide:z-30 max-wide:shadow-lg",
                  !isOpen && "max-wide:hidden",
                )}
              >
                <Sidebar
                  onNavigate={() => {
                    setIsOpen(false);
                  }}
                />
              </aside>
              <main ref={content} tabIndex={-1} className="min-w-0 flex-1 overflow-y-auto outline-none">
                <Suspense fallback={<p className="p-6">Opening ...</p>}>
                  <Outlet />
                </Suspense>
              </main>
            </div>
          </div>
        </DialogHost>
      </LeavingHost>
      <WhenUnused />
      <Notices />
    </TooltipProvider>
  );
}
