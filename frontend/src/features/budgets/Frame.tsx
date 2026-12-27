import { ChevronLeft, ChevronRight } from "lucide-react";
import type { ReactNode } from "react";
import { useSearchParams } from "react-router";
import { IconButton } from "../../components/Button";
import { Page } from "../../components/Page";
import { PageTabs } from "../../components/PageTabs";
import { today } from "../../lib/dates";

const PAGES = [
  { to: "/budgets", name: "Plan and expenses" },
  { to: "/budgets/compare", name: "Compare years" },
];
const digits = (text: string | null) => (text !== null && /^\d{1,4}$/.test(text) ? Number.parseInt(text, 10) : null);

/** The year and month on the page. They are in its address, so the way back leads to the same place. */
export function usePlace() {
  const [params, setParams] = useSearchParams();
  const now = today();
  const thisYear = Number.parseInt(now, 10);
  const year = Math.min(2199, Math.max(1901, digits(params.get("year")) ?? thisYear));
  const usual = year === thisYear ? Number.parseInt(now.slice(5, 7), 10) : year < thisYear ? 12 : 1;
  const month = Math.min(12, Math.max(1, digits(params.get("month")) ?? usual));
  const other = Math.min(2199, Math.max(1901, digits(params.get("other")) ?? year - 1));
  return {
    year, month, other, thisYear,
    search: `?year=${year}`,
    go: (place: Partial<Record<"year" | "month" | "other", number>>) => {
      setParams(
        Object.fromEntries(Object.entries({ ...Object.fromEntries(params), ...place }).map(([name, value]) => [name, String(value)])),
        { replace: true },
      );
    },
  };
}

export function YearChoice({ label, year, onChange }: { label: string; year: number; onChange: (year: number) => void }) {
  return (
    <span className="flex items-center gap-0.5" role="group" aria-label={label}>
      <IconButton label={`${label}: ${year - 1}`} onClick={() => { onChange(year - 1); }}>
        <ChevronLeft />
      </IconButton>
      <span className="min-w-10 text-center font-semibold tabular-nums">{year}</span>
      <IconButton label={`${label}: ${year + 1}`} onClick={() => { onChange(year + 1); }}>
        <ChevronRight />
      </IconButton>
    </span>
  );
}

export function Frame({ title, search, actions, children }: { title: string; search: string; actions: ReactNode; children: ReactNode }) {
  return (
    <Page title={title} heading="Budgets" help="budgets" tabs={<PageTabs label="Pages about budgets" pages={PAGES} search={search} />} actions={actions}>
      {children}
    </Page>
  );
}
