import { useSuspenseQuery } from "@tanstack/react-query";
import { Link, useLocation } from "react-router";
import { statusQuery } from "../../api/queries";

/** Above every page, until the user has seen what the application has entered by itself. */
export function RecurringReminder() {
  const { data: { recurring: { unseen } } } = useSuspenseQuery(statusQuery);
  const { pathname } = useLocation();
  const isShown = unseen > 0 && pathname !== "/recurring";
  return (
    <div className={isShown ? "border-b border-accent/20 bg-accent-soft px-4 py-1 text-center text-slate-800" : "contents"}>
      <p aria-live="polite">
        {isShown && (
          <>
            {unseen === 1 ? "One recurring transaction was entered" : `${unseen} recurring transactions were entered`} automatically.{" "}
            <Link to="/recurring" className="font-medium text-accent-dark underline">
              Show
            </Link>
          </>
        )}
      </p>
    </div>
  );
}
