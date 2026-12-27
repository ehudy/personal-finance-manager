import { NavLink } from "react-router";
import { cn } from "../lib/cn";

/** The way between pages that belong together, right after the title. */
export function PageTabs({ label, pages, search = "" }: {
  label: string; pages: readonly { to: string; name: string }[]; search?: string;
}) {
  return (
    <nav aria-label={label} className="flex flex-wrap gap-1">
      {pages.map(({ to, name }) => (
        <NavLink
          key={to}
          to={`${to}${search}`}
          end
          className={({ isActive }) =>
            cn("rounded-md px-2.5 py-0.5", isActive ? "bg-accent-soft font-medium text-accent" : "text-slate-600 hover:bg-slate-100")
          }
        >
          {name}
        </NavLink>
      ))}
    </nav>
  );
}
